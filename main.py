"""Módulo principal da simulação de sistema hospitalar multi-agente com dashboard web.

Este módulo orquestra a simulação completa (criação, configuração e encerramento de todos os agentes)
e fornece um servidor web embutido (AIOHTTP) para um dashboard em tempo real via WebSockets.
Inclui o WebAgent, que funciona como gateway de comunicação entre o backend SPADE e o frontend.
"""

import asyncio
import spade
import aiohttp
import aiohttp.web
import json
import time
from statistics import mean
import random 
from asyncio import Queue

from spade.behaviour import CyclicBehaviour, PeriodicBehaviour 
from spade.message import Message
from hospital import HospitalAgent
from ambulance import AmbulanceAgent
from doctor import DoctorAgent
from supply import SupplyAgent


simulation_agents = []
web_app = aiohttp.web.Application()

class WebAgent(spade.agent.Agent):
    """Agente SPADE que faz a ponte entre o backend (SPADE) e o frontend (WebSocket).
    
    Recebe atualizações de status e logs dos agentes e reencaminha para o dashboard.
    Agrega métricas em tempo real e armazena os resultados finais.
    
    Attributes:
        app (aiohttp.web.Application): Referência à aplicação web AIOHTTP.
        web_queue (asyncio.Queue): Fila para receber comandos do frontend (ex: START_SIMULATION).
        simulation_running (bool): Flag que indica se a simulação está a decorrer.
        sim_agents_refs (dict): Referências vivas aos agentes para agregação de métricas.
        simulation_start_time (float): Timestamp de início da simulação.
        simulation_duration (int): Duração total da simulação em segundos.
        last_metrics (dict | None): Últimas métricas calculadas no final da simulação.
    """
    
    def __init__(self, jid, password, app):
        """Inicializa o WebAgent."""
        super().__init__(jid, password)
        self.app = app 
        self.agent_id = jid.split('@')[0]
        self.web_queue = Queue()
        
        self.simulation_running = False
        self.last_metrics = None
        self.sim_agents_refs = {'hospitals': [], 'ambulances': [], 'doctors': [], 'supply': None}
        self.simulation_start_time = 0
        self.simulation_duration = 0

    async def send_to_frontend(self, data: dict):
        """Envia dados JSON para todos os clientes WebSocket conectados."""
        dead_sockets = [] 
        for ws in self.app["websockets"]:
            try:
                await ws.send_json(data)
            except Exception as e:
                dead_sockets.append(ws)
        
        for ws in dead_sockets:
            if ws in self.app["websockets"]:
                self.app["websockets"].remove(ws)

    async def send_web_update(self, update_type: str, data: dict):
        """Função auxiliar para enviar atualizações com o tipo correto."""
        data["type"] = update_type
        await self.send_to_frontend(data)

    class ReceiveMessagesBehaviour(CyclicBehaviour):
        """Comportamento cíclico que recebe mensagens dos agentes SPADE e comandos do browser (via web_queue)."""
        
        async def check_web_queue(self):
            """Verifica a queue por comandos do browser (ex: START_SIMULATION)."""
            try:
                data = self.agent.web_queue.get_nowait()
                
                if data.get("type") == "START_SIMULATION":
                    if self.agent.simulation_running:
                        await self.agent.send_to_frontend({"type": "LOG", "message": "AVISO: Simulação já a decorrer.", "level": "warning"})
                    else:
                        asyncio.create_task(start_simulation(data, self.agent))
                    
            except asyncio.QueueEmpty:
                pass 
            except Exception as e:
                print(f"[{self.agent.agent_id}] Erro ao ler a web_queue: {e}")

        async def check_spade_messages(self):
            """Verifica mensagens dos outros agentes SPADE e encaminha para o frontend."""
            msg = await self.receive(timeout=0.2) 
            if msg:
                try:
                    body = json.loads(msg.body)
                    msg_type = body.get("type")
                    
                    if msg_type in ("HOSPITAL_UPDATE", "DOCTOR_UPDATE", "AMBULANCE_UPDATE", "SUPPLY_UPDATE", "LOG"):
                        await self.agent.send_to_frontend(body)

                except Exception as e:
                    print(f"[{self.agent.agent_id}] Erro ao processar mensagem SPADE: {e}")

        async def run(self):
            """Executa o ciclo principal verificando queue e mensagens SPADE."""
            await self.check_web_queue()
            await self.check_spade_messages()
    
    class PeriodicMetricsBehaviour(PeriodicBehaviour):
        """Comportamento que envia métricas em tempo real para o dashboard (a cada 1s)."""
        
        async def run(self):
            if self.agent.simulation_running:
                metrics_data = self.agent.calculate_real_time_metrics() 
                await self.agent.send_web_update("REAL_TIME_METRICS", metrics_data)
    
    def calculate_real_time_metrics(self):
        """Calcula e agrega métricas de tempo real de todos os agentes.

        Returns:
            dict: Dicionário contendo o estado atual da rede e indicadores chave.
        """
        
        elapsed_time = 0
        if self.simulation_running and self.simulation_start_time > 0:
            elapsed_time = time.time() - self.simulation_start_time
        
        if not self.simulation_running and self.simulation_duration > 0 and elapsed_time == 0:
            elapsed_time = self.simulation_duration


        total_beds = 0
        occupied_beds = 0
        critical_stock_count = 0
        free_ambulances = 0
        active_emergencies = 0 
        total_cnp_times = []
        
        total_rejected = 0
        total_processed = 0
        total_staff = 0
        staff_occupied = 0

      
        for h_agent in self.sim_agents_refs['hospitals']:
            if h_agent.is_alive():
                total_beds += h_agent.beds_total
                occupied_beds += (h_agent.beds_total - h_agent.beds_available)
                
                total_staff += h_agent.staff_total
                staff_occupied += (h_agent.staff_total - h_agent.staff_available)

                if hasattr(h_agent, 'cnp_time_history'):
                    total_cnp_times.extend(h_agent.cnp_time_history)

                if h_agent.supplies_available <= 5:
                    critical_stock_count += 1
                
                active_emergencies += len(h_agent.patients)
                if hasattr(h_agent, 'cfp_open') and h_agent.cfp_open:
                    active_emergencies += 1

        for a_agent in self.sim_agents_refs['ambulances']:
            if a_agent.is_alive():
                status = getattr(a_agent, 'current_status', 'Livre') 
                if status == 'Livre':
                    free_ambulances += 1
                
                if status not in ['Livre']:
                    active_emergencies += 1
                    
                total_rejected += a_agent.patients_rejected
                total_processed += a_agent.patients_processed


       
        avg_occupancy = (occupied_beds / total_beds) * 100 if total_beds > 0 else 0
        avg_cnp_time = mean(total_cnp_times) if total_cnp_times else 0
        rejection_rate = (total_rejected / total_processed) * 100 if total_processed > 0 else 0
        
        staff_utilization = (staff_occupied / total_staff) * 100 if total_staff > 0 else 0


        network_status = "NORMAL"
        if critical_stock_count > 0 or avg_occupancy > 75 or staff_utilization > 85:
            network_status = "ALERTA"
        if avg_occupancy > 95 or active_emergencies > 10 or staff_utilization > 95:
            network_status = "COLAPSO"

        return {
            "elapsed_time": round(elapsed_time, 1),
            "duration": self.simulation_duration,
            "avg_occupancy": f"{avg_occupancy:.1f}",
            "active_emergencies": active_emergencies,
            "free_ambulances": free_ambulances,
            "critical_stock_hospitals": critical_stock_count,
            "network_status": network_status,
            "avg_cnp_time": f"{avg_cnp_time:.2f}",
            "rejection_rate": f"{rejection_rate:.1f}",
            "staff_utilization": f"{staff_utilization:.1f}"
        }


    async def setup(self):
        """Configura o agente e adiciona os comportamentos necessários."""
        print(f"[{self.agent_id}] Agente Web iniciado. JID: {self.jid}")
        self.add_behaviour(self.ReceiveMessagesBehaviour())
        self.add_behaviour(self.PeriodicMetricsBehaviour(period=1.0)) 

def compute_fairness(values):
    """Calcula a métrica de justiça (fairness) entre valores usando o coeficiente de Gini.

    Args:
        values (list[int]): Lista de valores (ex: pacientes tratados por cada hospital).

    Returns:
        float: O valor de Fairness (1.0 = distribuição perfeita).
    """
    if not values or all(v == 0 for v in values): return 1.0
    try:
        n = len(values)
        m = mean(values)
        if m == 0: return 1.0 
        diff = sum(abs(values[i] - values[j]) for i in range(n) for j in range(n))
        gini = diff / (2 * n * n * m)
        return max(0.0, min(1.0, 1.0 - gini))
    except Exception as e:
        print(f"Erro ao calcular fairness: {e}")
        return 0.0

async def start_simulation(config: dict, web_agent: WebAgent):
    """Inicia e executa uma simulação completa do sistema hospitalar.

    Cria todos os agentes com base na `config` recebida do frontend,
    interliga-os, executa a simulação pela duração definida e calcula as métricas finais.

    Args:
        config (dict): Dicionário de configuração lido do dashboard (e.g., duração, num_hospitals).
        web_agent (WebAgent): A instância do agente web.
    """
    
    global simulation_agents 
    simulation_agents = [] 
    
    web_agent_jid = str(web_agent.jid)
    
    web_agent.sim_agents_refs = {'hospitals': [], 'ambulances': [], 'doctors': [], 'supply': None} 
    supply_agent = None 
    
    summary_metrics = {} 
    
    try:
       
        sim_duration = config.get("duration", 60)
        num_hospitals = config.get("num_hospitals", 3)
        num_doctors = config.get("num_doctors", 3)
        num_ambulances = config.get("num_ambulances", 1)
        default_beds = config.get("default_beds", 3)
        default_staff = config.get("default_staff", 2)
        default_supplies = config.get("default_supplies", 6)
        initial_stock = config.get("initial_supply_stock", 100) 
        
     
        if num_hospitals <= 0 or num_doctors <= 0 or num_ambulances <= 0 or sim_duration <= 0:
           
            return 
        
       
        web_agent.simulation_running = True 
        web_agent.simulation_start_time = time.time()  
        web_agent.simulation_duration = sim_duration 

        await web_agent.send_to_frontend({"type": "LOG", "message": "Configuração recebida. A iniciar simulação...", "level": "success"})
        
        
        supply_agent = SupplyAgent("supply@localhost", "1234")
        supply_agent.stock = initial_stock 
        supply_agent.web_agent_jid = web_agent_jid 
        await supply_agent.start(auto_register=True)
        simulation_agents.append(supply_agent)
        web_agent.sim_agents_refs['supply'] = supply_agent

       
        hospitals = []
        h_jids = []
        for i in range(1, num_hospitals + 1):
            h = HospitalAgent(
                f"hospital{i}@localhost", "1234",
                beds=default_beds,
                staff=default_staff,
                supplies=default_supplies
            )
            h_jids.append(h.jid)
            hospitals.append(h)
            
        doctors = []
        d_jids = []
        for i in range(1, num_doctors + 1):
            d = DoctorAgent(f"doctor{i}@localhost", "1234", web_agent_jid=web_agent_jid, hospital_jids=h_jids) 
            doctors.append(d)
            d_jids.append(d.jid)

      
        for h in hospitals:
            h.nearby_hospitals = [jid for jid in h_jids if jid != h.jid]
            h.supply_jid = supply_agent.jid
            h.doctor_jids = d_jids
            h.web_agent_jid = web_agent_jid 
            await h.start(auto_register=True)
            simulation_agents.append(h)
            web_agent.sim_agents_refs['hospitals'].append(h)
            
    
        for d in doctors:
            await d.start(auto_register=True)
            simulation_agents.append(d)
            web_agent.sim_agents_refs['doctors'].append(d)


        ambulances = []
        for i in range(1, num_ambulances + 1):
            amb = AmbulanceAgent(
                f"ambulance{i}@localhost", "1234",
                hospital_list=h_jids,
                arrival_interval=4.0, 
                surge_chance=0.2,     
                surge_size=3          
            )
            amb.web_agent_jid = web_agent_jid 
            await amb.start(auto_register=True)
            ambulances.append(amb)
            simulation_agents.append(amb)
            web_agent.sim_agents_refs['ambulances'].append(amb)
        
        await web_agent.send_to_frontend({"type": "LOG", "message": f"Simulação iniciada! A decorrer por {sim_duration} segundos.", "level": "success"})
        
        
        await asyncio.sleep(sim_duration)
        
        await web_agent.send_to_frontend({"type": "LOG", "message": "Tempo esgotado. A encerrar simulação...", "level": "warning"})

     
        stop_tasks = [agent.stop() for agent in simulation_agents if agent.is_alive()]
        if stop_tasks:
            await asyncio.gather(*stop_tasks)
        
        await web_agent.send_to_frontend({"type": "LOG", "message": "Agentes parados. A calcular métricas...", "level": "info"})
      
        total_proc = sum(a.patients_processed for a in ambulances)
        admitted = sum(h.patients_treated for h in hospitals)
        discharged = sum(h.patients_discharged for h in hospitals)
        rejected = total_proc - admitted
        
        total_dis_time = sum(h.total_discharge_time for h in hospitals)
        avg_treat = (total_dis_time / discharged) if discharged > 0 else 0
        
        all_transport_times = []
        for a in ambulances:
            all_transport_times.extend([v['transport_time'] for v in a.patient_tracking.values() if 'transport_time' in v])
        avg_trans = mean(all_transport_times) if all_transport_times else 0
        
        fairness = compute_fairness([h.patients_treated for h in hospitals])
        
        all_cnp_times = []
        total_cnp_initiated = 0
        for h in hospitals:
            if hasattr(h, 'cnp_time_history'):
                all_cnp_times.extend(h.cnp_time_history) 
            if hasattr(h, 'cnp_initiated_count'):
                total_cnp_initiated += h.cnp_initiated_count 
                
        avg_cnp_time_final = mean(all_cnp_times) if all_cnp_times else 0
        
        rejection_rate_final = (rejected / total_proc) * 100 if total_proc > 0 else 0

        total_staff_final = sum(h.staff_total for h in hospitals)
        staff_occupied_final = total_staff_final - sum(h.staff_available for h in hospitals)
        staff_utilization_final = (staff_occupied_final / total_staff_final) * 100 if total_staff_final > 0 else 0


        summary_metrics = {
            "processed": total_proc,
            "admitted": admitted,
            "rejected": rejected,
            "altas": discharged,
            "avg_treat": round(avg_treat, 2),
            "avg_trans": round(avg_trans, 2),
            "fairness": round(fairness, 2),
            "avg_cnp_time_final": round(avg_cnp_time_final, 2), 
            "rejection_rate_final": round(rejection_rate_final, 2), 
            "staff_utilization_final": round(staff_utilization_final, 2), 
            "cnp_total_initiated": total_cnp_initiated, 
            
            "supply_received": supply_agent.total_pedidos_recebidos if supply_agent else 0,
            "supply_refused": supply_agent.total_pedidos_recusados if supply_agent else 0,
            "supply_delivered": supply_agent.total_items_entregues if supply_agent else 0,
            "supply_final_stock": supply_agent.stock if supply_agent else 0,
        }
        
    except Exception as e:
        print(f"Erro CRÍTICO na simulação: {e}")
        await web_agent.send_to_frontend({"type": "LOG", "message": f"Erro CRITICAL: {e}", "level": "error"})
    finally:
        
        web_agent.simulation_running = False 
        web_agent.simulation_start_time = 0 
        
        stop_tasks_finally = [agent.stop() for agent in simulation_agents if agent.is_alive()]
        if stop_tasks_finally:
            await asyncio.gather(*stop_tasks_finally)
            
        print("Rotina de encerramento de simulação concluída.")
        await web_agent.send_to_frontend({"type": "LOG", "message": "Simulação concluída e agentes encerrados.", "level": "info"})
        
        if summary_metrics is None:
             summary_metrics = {}
             
        web_agent.last_metrics = summary_metrics 
        await web_agent.send_to_frontend({
            "type": "SIMULATION_END",
            "metrics": summary_metrics 
        })




async def http_get_handler(request):
    """Handler HTTP GET que serve o ficheiro dashboard.html."""
    try:
        return aiohttp.web.FileResponse('dashboard.html')
    except Exception:
       
        pass

async def websocket_handler(request):
    """Handler WebSocket que gere conexões com o browser.
    
    Recebe comandos do frontend (e.g., START_SIMULATION) e injeta-os no WebAgent.
    """
    ws = aiohttp.web.WebSocketResponse()
    await ws.prepare(request)
    
    request.app["websockets"].append(ws)
    web_agent = request.app["web_agent"]
    print(f"[Servidor Web] Cliente WebSocket conectado.")

    try:
        async for msg in ws:
            if msg.type == aiohttp.WSMsgType.TEXT:
                data = json.loads(msg.data)
                
                if data.get("type") == "START_SIMULATION":
                    await web_agent.web_queue.put(data)
                
                if data.get("type") == "GET_METRICS":
                    if hasattr(web_agent, "last_metrics") and web_agent.last_metrics is not None:
                        await ws.send_json({
                            "type": "SIMULATION_METRICS",
                            **web_agent.last_metrics
                        })
                    else:
                        await ws.send_json({
                            "type": "LOG",
                            "message": "Ainda não há métricas de uma simulação anterior.",
                            "level": "warning"
                        })

                    
            elif msg.type == aiohttp.WSMsgType.ERROR:
                print(f"Erro no WebSocket: {ws.exception()}")

    except Exception as e:
        print(f"Exceção no WebSocket: {e}")
        
    finally:
        if ws in request.app["websockets"]:
             request.app["websockets"].remove(ws)
        print(f"[Servidor Web] Cliente WebSocket desconectado.")

    return ws

if __name__ == "__main__":
    
    web_app["websockets"] = [] 
    web_agent = WebAgent("webagent@localhost", "1234", web_app)
    web_app["web_agent"] = web_agent 
    
    web_app.router.add_get("/", http_get_handler) 
    web_app.router.add_get("/ws", websocket_handler) 
    
    web_app.router.add_static('/static/', path='.', name='static') 
    
    async def run_server_and_agent():
        """Função assíncrona que inicia o WebAgent e o servidor web."""
        try:
            await web_agent.start(auto_register=True) 
            
            runner = aiohttp.web.AppRunner(web_app)
            await runner.setup()
            site = aiohttp.web.TCPSite(runner, 'localhost', 8080)
            print("================================================================")
            print(f"Servidor Web a correr em http://localhost:8080")
            print("Abra este link no seu browser.")
            print("================================================================")
            await site.start()
            
            while True:
                await asyncio.sleep(3600) 
        except Exception as e:
            print(f"Erro ao iniciar o servidor ou o WebAgent: {e}")
            print("Verifique se a porta 8080 está livre.")

    try:
        asyncio.run(run_server_and_agent())
    except KeyboardInterrupt:
        print("\nServidor encerrado manualmente (Ctrl+C).")
    except RuntimeError as e:
        if "Event loop is closed" not in str(e):
             print(f"\nErro de tempo de execução: {e}")