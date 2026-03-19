"""Módulo do agente ambulância responsável pelo transporte de pacientes e geração de demanda.

O AmbulanceAgent simula a chegada de pacientes com diferentes níveis de gravidade.
Implementa um roteamento otimizado (tentando hospitais por proximidade simulada) e
lida com o redirecionamento de pacientes via Contract Net Protocol (CNP) iniciado pelo hospital.
"""

import asyncio
import time
import random
import logging
import json
from spade.agent import Agent
from spade.behaviour import CyclicBehaviour
from spade.message import Message

logger = logging.getLogger("AmbulanceAgent")
logger.setLevel(logging.INFO)

class AmbulanceAgent(Agent):
    """Agente SPADE que representa uma ambulância.
    
    Processa pacientes periodicamente, determina a gravidade e transporta-os para o hospital
    escolhido (diretamente ou via CNP).
    
    Attributes:
        display_name (str): Nome de exibição da ambulância.
        hospital_list (list[str]): Lista de JIDs dos hospitais disponíveis.
        HOSPITAL_TRAVEL_TIMES (dict[str, float]): Mapeamento de JIDs de hospitais para
            tempos de viagem em segundos (simulados).
        patients_processed (int): Número total de pacientes processados.
        patients_admitted (int): Número de pacientes admitidos com sucesso.
        patients_rejected (int): Número de pacientes rejeitados.
        patient_tracking (dict): Dicionário que rastreia o estado (tempos, destino) de cada paciente.
        web_agent_jid (str): JID do agente web para comunicação com dashboard.
        arrival_interval (float): Intervalo médio entre chegadas de pacientes.
        surge_chance (float): Probabilidade de ocorrer um surto (0.0-1.0).
        surge_size (int): Número máximo de pacientes num surto.
        patients_completed (set): Conjunto de IDs de pacientes já processados.
        current_status (str): Estado atual interno da ambulância ('Livre', 'Em Trânsito', 'Aguardando CNP', etc.).
    """
    
    HOSPITAL_TRAVEL_TIMES = {
        "hospital1@localhost": 1.5, 
        "hospital2@localhost": 3.0, 
        "hospital3@localhost": 2.0  
    }

    def __init__(self, jid, password, hospital_list, 
                 arrival_interval=5.0, surge_chance=0.0, surge_size=1):
        """Inicializa o agente ambulância com os parâmetros de simulação.
        
        Args:
            jid (str): O JID do agente.
            password (str): A senha do agente.
            hospital_list (list[str]): JIDs dos hospitais na rede.
            arrival_interval (float): Intervalo médio de geração de pacientes.
            surge_chance (float): Chance de gerar um surto.
            surge_size (int): Tamanho máximo de um surto.
        """
        super().__init__(jid, password)
        self.display_name = jid.split("@")[0] 
        self.hospital_list = hospital_list
        self.patients_processed = 0 
        self.patients_admitted = 0
        self.patients_rejected = 0
        self.patient_tracking = {} 
        self.web_agent_jid = None 
        self.arrival_interval = arrival_interval
        self.surge_chance = surge_chance
        self.surge_size = surge_size
        
        self.patients_completed = set()
        self.current_status = "Livre"
        
        temp_times = {}
        for h_jid in self.hospital_list:
           
            temp_times[str(h_jid)] = random.uniform(1.5, 3.5)
        
        self.HOSPITAL_TRAVEL_TIMES = temp_times


    class PatientGenerator(CyclicBehaviour): 
        """Comportamento cíclico que gera e processa pacientes, e gere a lógica de roteamento."""
        
        async def send_web_log(self, message, level="info"):
            """Envia uma mensagem de log para o dashboard web.
            
            Args:
                message (str): O conteúdo da mensagem de log.
                level (str): Nível de severidade do log ('info', 'warning', 'error', 'success').
            """
            if not self.agent.web_agent_jid: return
            try:
                msg = Message(to=self.agent.web_agent_jid)
                msg.body = json.dumps({
                    "type": "LOG",
                    "message": f"[{self.agent.display_name}] {message}",
                    "level": level
                })
                await self.send(msg) 
            except Exception as e:
                print(f"[{self.agent.display_name}] ERRO ao enviar log web: {e}")

        async def send_web_status(self, status, patient_id="", target=""):
            """Envia o estado atual (Livre/Em Trânsito/Aguardando CNP) para o dashboard web.
            
            Args:
                status (str): Novo estado da ambulância.
                patient_id (str): ID do paciente a bordo ou em processamento.
                target (str): JID do hospital alvo.
            """
            self.agent.current_status = status
            if not self.agent.web_agent_jid: return
            try:
                target_name = target.split('@')[0].capitalize() if target else ""
                
                data = {
                    "type": "AMBULANCE_UPDATE",
                    "id": self.agent.display_name, 
                    "status": status,
                    "patient_id": patient_id,
                    "target": target_name
                }
                msg = Message(to=self.agent.web_agent_jid)
                msg.body = json.dumps(data)
                await self.send(msg)
            except Exception as e:
                print(f"[{self.agent.display_name}] ERRO ao enviar status web: {e}")

        async def _send_request(self, hospital_jid, pid, sev, ptype):
            """Envia um pedido de admissão a um hospital e espera pela resposta.
            
            Args:
                hospital_jid (str): JID do hospital.
                pid (str): ID do paciente.
                sev (int): Severidade do paciente.
                ptype (str): Tipo do paciente.
            """
            msg = Message(to=hospital_jid)
            msg.set_metadata("type", "admission_request")
            msg.body = f"{pid}|{sev}|base|{ptype}"
            await self.send(msg)
            return await self.receive(timeout=3)

        async def process_patient_task(self):
            """Processa o ciclo de vida de um único paciente (geração, roteamento, admissão/redirecionamento, entrega)."""
            i = self.agent.patients_processed 
            self.agent.patients_processed += 1 
            pid = f"{self.agent.display_name.upper()}_{random.randint(1000,9999)}_{i}"
            severity = random.randint(1,5)
            ptype = "emergency" if severity <= 2 else "routine" 
            arrival_time = time.time()
            
            if pid in self.agent.patients_completed:
                return 

            self.agent.patient_tracking[pid] = {
                'arrival': arrival_time, 
                'status': 'processing',
                'severity': severity,
                'attempts': 0
            }

            await self.send_web_log(f"Processando {pid} (Gravidade: {severity})", "info")
            await self.send_web_status("A contactar hospitais", pid) 

            
            try:
                
                sorted_hospitals = sorted(self.agent.HOSPITAL_TRAVEL_TIMES.items(), key=lambda x: x[1])
                selected_hospital_jid = None
                
                for h_jid_str, travel_time in sorted_hospitals:
                    
                    self.agent.patient_tracking[pid]['attempts'] += 1
                    
                    await self.send_web_log(f"{pid}: Tentando {h_jid_str.split('@')[0]} (Travel: {travel_time:.1f}s)...", "info")
                    
                    reply = await self._send_request(h_jid_str, pid, severity, ptype)
                    
                    if not reply: 
                        await self.send_web_log(f"{pid}: TIMEOUT em {h_jid_str.split('@')[0]}. A tentar próximo...", "warning")
                        await asyncio.sleep(0.1) 
                        continue 
                    
                    status = reply.get_metadata("status")
                    
                    if status == "accepted":
                        
                        selected_hospital_jid = h_jid_str
                        self.agent.patient_tracking[pid]['status'] = 'direct_accepted'
                        break 
                    
                    if status == "fail":
                        
                        await self.send_web_log(f"{pid}: Recusado por {h_jid_str.split('@')[0]}. A aguardar CNP...", "warning")
                        await self.send_web_status("Aguardando CNP", pid)
                        
                        self.agent.patient_tracking[pid]['wait_time_start'] = time.time()
                        
                        cnp_reply = await self.receive(timeout=3.0) 
                        
                        self.agent.patient_tracking[pid]['wait_time_end'] = time.time()
                        
                        if cnp_reply and cnp_reply.get_metadata("status") == "redirect":
                            
                            selected_hospital_jid = cnp_reply.body.split('|')[2]
                            self.agent.patient_tracking[pid]['status'] = 'cnp_redirected'
                            await self.send_web_log(f"{pid}: Redirecionado (via CNP) para {selected_hospital_jid.split('@')[0]}", "info")
                            break 
                        else:
                            await self.send_web_log(f"{pid}: CNP de {h_jid_str.split('@')[0]} falhou. A tentar próximo...", "error")
                            await asyncio.sleep(0.1) 
                            continue 
                
                
                if selected_hospital_jid:
                    travel_time = self.agent.HOSPITAL_TRAVEL_TIMES.get(selected_hospital_jid, 2.0)
                    
                    self.agent.patient_tracking[pid]['destination'] = selected_hospital_jid
                    
                    
                    target_name = selected_hospital_jid.split('@')[0].capitalize()
                    await self.send_web_status("Em Trânsito", pid, target_name)
                    
                    await self.send_web_log(f"{pid}: VIAGEM FINAL para {target_name}...", "info")
                    await asyncio.sleep(travel_time)
                    
                    self.agent.patient_tracking[pid]['transport_time'] = time.time() - arrival_time
                    self.agent.patients_admitted += 1
                    
                    await self.send_web_log(f"{pid}: Entregue.", "success")
                else:
                    
                    self.agent.patients_rejected += 1
                    self.agent.patient_tracking[pid]['status'] = 'failed'
                    await self.send_web_log(f"{pid}: FALHA CRITICA (Rejeitado por todos).", "error")

            except Exception as e:
                await self.send_web_log(f"Erro CRÍTICO ao processar {pid}: {e}", "error")
            
            finally:
                await self.send_web_status("Livre")
                self.agent.patients_completed.add(pid)


        async def on_start(self):
            """Envia estado inicial 'Livre' quando o comportamento inicia."""
            await self.send_web_status("Livre")
            
        async def run(self):
            """Executa o ciclo principal de processamento de pacientes, incluindo a lógica de Surto."""
            
            if random.random() < self.agent.surge_chance:
                num_to_generate = random.randint(2, self.agent.surge_size)
                await self.send_web_log(f"🔥 SURTO DE EMERGÊNCIA! Gerando {num_to_generate} pacientes.", "error")
                
                tasks = []
                for _ in range(num_to_generate):
                    tasks.append(self.process_patient_task()) 
                await asyncio.gather(*tasks)
                await asyncio.sleep(self.agent.arrival_interval * num_to_generate * 0.5) 
                
            else:
                
                await self.process_patient_task()
                await asyncio.sleep(self.agent.arrival_interval)

    async def setup(self):
        """Configura o agente e adiciona o comportamento PatientGenerator."""
        self.current_status = "Livre" 
        print(f"[{self.display_name}] iniciado.")
        self.add_behaviour(self.PatientGenerator())