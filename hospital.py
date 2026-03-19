"""Módulo do agente hospital responsável pela admissão, gestão de recursos e coordenação de pacientes.

O HospitalAgent é o núcleo do sistema, gerindo recursos limitados (camas, staff, suprimentos)
e coordenando o fluxo de pacientes. Utiliza o Contract Net Protocol (CNP) para redirecionar
pacientes em caso de lotação.
"""

import asyncio 
import time
from dataclasses import dataclass
import random 
import json

from spade.agent import Agent
from spade.behaviour import CyclicBehaviour, OneShotBehaviour, PeriodicBehaviour
from spade.message import Message

@dataclass
class PatientRecord:
    """Registo de um paciente internado no hospital.
    
    Attributes:
        id (str): Identificador único do paciente.
        severity (int): Nível de severidade (1-5, menor é mais grave).
        patient_type (str): Tipo do paciente ("emergency" ou "routine").
        admission_time (float): Timestamp da admissão.
        length_of_stay (float): Duração prevista do internamento em segundos.
        staff_assigned (bool): Se o paciente já tem staff atribuído.
    """
    id: str
    severity: int
    patient_type: str
    admission_time: float
    length_of_stay: float
    staff_assigned: bool = False 

class HospitalAgent(Agent):
    """Agente SPADE que representa um hospital.
    
    Gere recursos e coordena a admissão de pacientes. Quando lotado, inicia um CNP
    para encontrar outro hospital disponível. Inclui comunicação web para atualização do dashboard.
    
    Attributes:
        display_name (str): Nome de exibição do hospital.
        beds_total (int): Número total de camas.
        beds_available (int): Número de camas disponíveis.
        staff_total (int): Número total de staff.
        staff_available (int): Número de staff disponível.
        supplies_total (int): Quantidade total de suprimentos.
        supplies_available (int): Quantidade de suprimentos disponíveis.
        admission_lock (asyncio.Lock): Lock para sincronização de admissões em ambientes concorrentes.
        patients (list[PatientRecord]): Lista de pacientes internados.
        nearby_hospitals (list[str]): Lista de JIDs de hospitais vizinhos para o CNP.
        doctor_jids (list[str]): Lista de JIDs de médicos disponíveis.
        supply_jid (str): JID do agente de suprimentos.
        web_agent_jid (str): JID do agente web para comunicação com dashboard.
        patients_treated (int): Contador de pacientes admitidos (diretos ou via CNP).
        patients_rejected (int): Contador de pacientes rejeitados (após falha do CNP).
        patients_discharged (int): Contador de pacientes com alta.
        total_discharge_time (float): Tempo total de internamentos para cálculo de métricas.
        cnp_time_history (list[float]): Histórico de tempos de negociação CNP.
        cnp_initiated_count (int): Número de CNPs iniciados.
        cnp_proposals_received (int): Número de propostas CNP recebidas.
        cnp_internal_rejections (int): Número de recusas internas no CNP.
        supplies_requests_pending (int): Número de pedidos de suprimentos pendentes.
        cfp_open (bool): Se há um CFP (Call For Proposal) aberto.
        cfp_patient (str): ID do paciente do CFP atual.
        cfp_proposals (dict): Dicionário de propostas recebidas no CNP.
        pending_assignments (dict): Dicionário de atribuições pendentes a médicos.
    """
    
    def __init__(self, jid, password, beds=0, staff=0, supplies=0):
        """Inicializa o agente hospital com capacidades de recursos.
        
        Args:
            jid (str): O JID do agente (endereço XMPP).
            password (str): A senha do agente.
            beds (int): Capacidade total de camas.
            staff (int): Capacidade total de staff.
            supplies (int): Capacidade inicial de suprimentos.
        """
        super().__init__(jid, password)
        self.display_name = jid.split("@")[0] 

        self.beds_total = beds
        self.beds_available = beds
        self.staff_total = staff
        self.staff_available = staff
        self.supplies_total = supplies
        self.supplies_available = supplies
        
        self.admission_lock = asyncio.Lock()

        self.patients = []
        self.nearby_hospitals = []
        self.doctor_jids = [] 
        self.supply_jid = None 
        self.web_agent_jid = None 

        self.patients_treated = 0
        self.patients_rejected = 0 
        self.patients_discharged = 0
        self.total_discharge_time = 0
        
      
        self.cnp_time_history = [] 
        self.cnp_initiated_count = 0           
        self.cnp_proposals_received = 0        
        self.cnp_internal_rejections = 0       
        self.supplies_requests_pending = 0  
        
        self.cfp_open = False
        self.cfp_patient = None
        self.cfp_proposals = {}
        self.pending_assignments = {} 

    async def send_web_log(self, behaviour, message, level="info"):
        """Envia uma mensagem de log para o dashboard web.

        Args:
            behaviour (spade.behaviour.Behaviour): O comportamento que envia a mensagem.
            message (str): O conteúdo da mensagem de log.
            level (str): Nível de severidade do log ('info', 'warning', 'error', 'success').
        """
        if not self.web_agent_jid: return
        try:
            msg = Message(to=self.web_agent_jid)
            msg.body = json.dumps({
                "type": "LOG",
                "message": f"[{self.display_name}] {message}",
                "level": level
            })
            await behaviour.send(msg)
        except Exception as e:
            print(f"[{self.display_name}] ERRO ao enviar log web: {e}")

    async def send_web_status(self, behaviour):
        """Envia o estado atual (camas, staff, suprimentos) para o dashboard web."""
        if not self.web_agent_jid: return
        try:
            data = {
                "type": "HOSPITAL_UPDATE",
                "id": self.display_name,
                "beds": self.beds_available,
                "total_beds": self.beds_total,
                "staff": self.staff_available,
                "total_staff": self.staff_total,
                "supplies": self.supplies_available
            }
            msg = Message(to=self.web_agent_jid)
            msg.body = json.dumps(data)
            await behaviour.send(msg)
        except Exception as e:
            print(f"[{self.display_name}] ERRO ao enviar status web: {e}")

    class CNPInitiator(OneShotBehaviour):
        """Comportamento que inicia um protocolo CNP (Contract Net Protocol) quando o hospital está lotado.
        
        O CNP busca o melhor hospital vizinho para redirecionar um paciente.
        """
        
        def __init__(self, patient_data):
            super().__init__()
            self.patient_data = patient_data

        async def run(self):
            """Executa o protocolo CNP completo (CFP, espera Propostas, Envia Accept/Reject, Redireciona Ambulância)."""
            pid, severity, ptype, ambulance_jid = self.patient_data
            
            start_time = time.time() 
            
            self.agent.cnp_initiated_count += 1
            self.agent.cfp_open = True
            self.agent.cfp_proposals = {}
            
            for h in self.agent.nearby_hospitals:
                msg = Message(to=h)
                msg.set_metadata("type", "cfp")
                msg.body = f"{pid}|{severity}|{ptype}"
                await self.send(msg) 
            
            await self.agent.send_web_log(self, f"CNP iniciado para {pid}. A enviar CFP...", "info")

            await asyncio.sleep(0.5) 
            
            
            scored_proposals = [(score, jid) for jid, score in self.agent.cfp_proposals.items() if score > 0] 
            
            if not scored_proposals:
                self.agent.cnp_time_history.append(time.time() - start_time) 
                
                await self.agent._final_reject(pid, ambulance_jid, self)
                return

            scored_proposals.sort(key=lambda x: (-x[0], x[1])) 
            best_score, best_hospital = scored_proposals[0]

            await self.agent.send_web_log(self, f"CNP para {pid}: Vencedor {best_hospital.split('@')[0]} (Score: {best_score:.2f})", "info")

          
            msg = Message(to=best_hospital)
            msg.set_metadata("type", "accept_proposal")
            msg.body = f"{pid}|{severity}|{ptype}"
            await self.send(msg)

       
            for h in self.agent.cfp_proposals:
                if h != best_hospital and self.agent.cfp_proposals.get(h, 0) > 0:
                    r = Message(to=h)
                    r.set_metadata("type", "reject_proposal")
                    r.body = pid
                    await self.send(r)
            
           
            reply = Message(to=str(ambulance_jid))
            reply.set_metadata("type", "admission_reply")
            reply.set_metadata("status", "redirect") 
            reply.body = f"REDIRECT|{pid}|{best_hospital}"
            await self.send(reply)
            
            
            self.agent.cnp_time_history.append(time.time() - start_time) 

            self.agent.cfp_open = False
            self.agent.cfp_patient = None
            
    class SupplyCheckBehaviour(PeriodicBehaviour):
        """Comportamento periódico que verifica o stock de suprimentos e envia pedido se necessário."""
        
        def __init__(self):
            super().__init__(period=10) 
            
        async def run(self):
            """Verifica stock e envia pedido ao SupplyAgent se o nível for crítico."""
            
            if self.agent.supplies_available < 5 and self.agent.supplies_requests_pending == 0:
                if self.agent.supply_jid:
                   
                    amount = max(5, self.agent.supplies_total - self.agent.supplies_available)
                    msg = Message(to=self.agent.supply_jid)
                    msg.set_metadata("type", "supply_request")
                    msg.body = str(amount)
                    await self.send(msg) 
                    self.agent.supplies_requests_pending += 1 
                    await self.agent.send_web_log(self, f"Pedido de {amount} suprimentos enviado.", "info")

    class AssignmentMonitor(PeriodicBehaviour):
        """Comportamento periódico que monitoriza e atribui pacientes a médicos disponíveis."""
        
        def __init__(self):
            super().__init__(period=1)
            
        async def run(self):
            """Verifica pacientes sem staff e envia REQUEST a um DoctorAgent aleatório."""
            async with self.agent.admission_lock: 
                
                patient = next((p for p in self.agent.patients if not p.staff_assigned and p.id not in self.agent.pending_assignments), None)
            
            if not patient or self.agent.staff_available < 1 or not self.agent.doctor_jids:
                 return

            doctor_jid = random.choice(self.agent.doctor_jids) 
            
            request = Message(to=str(doctor_jid))
            request.set_metadata("type", "assignment_request")
            request.set_metadata("performative", "inform") 
            
           
            los = random.uniform(8, 16) if patient.patient_type == "routine" else random.uniform(10, 20)
            patient.length_of_stay = los
            
            request.body = json.dumps({
                "type": "assignment_request",
                "patient_id": patient.id,
                "treatment_time": round(los, 2),
                "severity": patient.severity
            })
            
        
            self.agent.pending_assignments[patient.id] = str(doctor_jid)
            self.agent.staff_available -= 1 
            await self.agent.send_web_status(self) 
            
            await self.send(request) 
            
            d_name = str(doctor_jid).split('@')[0]
            await self.agent.send_web_log(self, f"REQUEST (Staff) p/ {patient.id} ao {d_name}. Staff: {self.agent.staff_available}", "info")

    class HospitalBehaviour(CyclicBehaviour):
        """Comportamento cíclico principal que processa todas as mensagens de entrada."""
        
        async def on_start(self):
            """Envia o estado inicial do hospital ao dashboard."""
            await self.agent.send_web_status(self)
            
        async def run(self):
            """Processa mensagens recebidas (Admission, CNP, Discharge, Supply Response, etc.)."""
            msg = await self.receive(timeout=0.1) 
            if not msg or not msg.body: return 

            mtype = msg.get_metadata("type")
            performative = msg.get_metadata("performative") 
            
            if mtype == "admission_request":
                await self.agent._handle_admission_request(msg, self)
            elif mtype == "cfp":
                await self.agent._handle_cfp(msg, self)
            elif mtype == "propose":
                await self.agent._handle_proposal(msg, self) 
            elif mtype == "refuse": 
                if "NO_RESOURCES" in msg.body: await self.agent._handle_cnp_refuse(msg, self)
                elif "STOCK" in msg.body: await self.agent._handle_supply_refuse(msg, self)
                elif "BUSY" in msg.body: await self.agent._handle_assignment_refuse(msg, self)
            elif mtype == "accept_proposal":
                await self.agent._handle_accept(msg, self)
            elif mtype == "reject_proposal":
                await self.agent.send_web_log(self, f"CNP: Proposta para {msg.body} rejeitada.", "info")
            
            elif performative == "inform": 
                try:
                    content = json.loads(msg.body)
                    if content.get("type") == "assignment_agree":
                         await self.agent._handle_assignment_agree(msg, self)
                    elif content.get("type") == "supply_response":
                         await self.agent._handle_supply_response(msg, self)
                except json.JSONDecodeError:
                    if performative == "discharge_notification":
                        await self.agent._handle_discharge(msg, self)
                    elif mtype == "supply_response": 
                        await self.agent._handle_supply_response(msg, self)
                    else:
                        pass
            
            elif mtype == "supply_response": 
                await self.agent._handle_supply_response(msg, self)
            elif performative == "discharge_notification": 
                 await self.agent._handle_discharge(msg, self)


    async def _handle_admission_request(self, msg, behaviour):
        """Processa um pedido de admissão de uma ambulância.

        Args:
            msg (spade.message.Message): A mensagem de pedido de admissão.
            behaviour (spade.behaviour.Behaviour): O comportamento que recebeu a mensagem.
        """
        async with self.admission_lock:
            ambulance_jid = str(msg.sender)
            patient_id, severity_str, loc, ptype = msg.body.split("|") 
            severity = int(severity_str)
            
            reply = Message(to=ambulance_jid)
            reply.set_metadata("type", "admission_reply")

           
            if any(p.id == patient_id for p in self.patients):
                await self.send_web_log(behaviour, f"Aviso: Pedido duplicado para {patient_id} (já admitido).", "warning")
                reply.set_metadata("status", "accepted") 
                reply.body = f"ACCEPTED|{patient_id}"
                await behaviour.send(reply)
                return

           
            can = (self.beds_available >= 1 and self.staff_available >= 1 and self.supplies_available >= 1)

            if can:
                
                self.beds_available -= 1 
                self.supplies_available -= 1
                new_patient = PatientRecord(patient_id, severity, ptype, time.time(), 0, staff_assigned=False)
                self.patients.append(new_patient)
                
        
                self.patients.sort(key=lambda p: (p.severity, p.admission_time)) 
                
                self.patients_treated += 1

                reply.set_metadata("status", "accepted")
                reply.body = f"ACCEPTED|{patient_id}"
                
                await self.send_web_log(behaviour, f"ACEITE {patient_id} (Prio: {severity}). Camas: {self.beds_available}", "success")
                await self.send_web_status(behaviour)
                await behaviour.send(reply)
                return 

           
            reply.set_metadata("status", "fail")
            reply.body = f"REJECTED|{patient_id}"
            await behaviour.send(reply)
            
            await self.send_web_log(behaviour, f"RECUSADO {patient_id}. A iniciar CNP...", "warning")
            patient_data = (patient_id, severity, ptype, ambulance_jid)
            self.add_behaviour(self.CNPInitiator(patient_data))
    
    async def _handle_proposal(self, msg, behaviour):
        """Processa uma mensagem de PROPOSE recebida durante um CNP."""
        if self.cfp_open:
            self.cnp_proposals_received += 1
            hospital = str(msg.sender)
            prop = msg.body 
            try: self.cfp_proposals[hospital] = float(prop) 
            except ValueError: self.cfp_proposals[hospital] = -1.0 

    async def _handle_cnp_refuse(self, msg, behaviour):
        """Processa uma mensagem de REFUSE recebida durante um CNP."""
        if self.cfp_open:
            self.cnp_proposals_received += 1
            self.cfp_proposals[str(msg.sender)] = -1.0 
            await self.send_web_log(behaviour, f"CNP: REFUSE de {str(msg.sender).split('@')[0]}.", "info")

    async def _handle_cfp(self, msg, behaviour):
        """Processa um CFP (Call For Proposal) recebido de outro hospital (Participante CNP)."""
        pid, severity_str, ptype = msg.body.split("|")
        await self.send_web_log(behaviour, f"FIPA: CFP recebido para {pid}.", "info")
        
        async with self.admission_lock:
           
            if any(p.id == pid for p in self.patients):
                 reply = Message(to=str(msg.sender))
                 reply.set_metadata("type", "refuse")
                 reply.body = "NO_RESOURCES" 
                 await behaviour.send(reply)
                 return

            can = (self.beds_available >= 1 and self.staff_available >= 1 and self.supplies_available >= 1)

            reply = Message(to=str(msg.sender))
            if not can:
                reply.set_metadata("type", "refuse")
                reply.body = "NO_RESOURCES"
            else:
                reply.set_metadata("type", "propose")
               
                score = (self.beds_available * 0.5) + (self.staff_available * 0.3) + (self.supplies_available * 0.2)
                reply.body = str(round(score, 2))
            
            await behaviour.send(reply)
            
    async def _handle_accept(self, msg, behaviour):
        """Processa uma aceitação de proposta CNP (paciente redirecionado para este hospital)."""
        async with self.admission_lock:
            try:
                pid, severity_str, ptype = msg.body.split("|")
                severity = int(severity_str)
            except ValueError:
                pid, severity, ptype = msg.body, 0, "routine"
            

            if self.beds_available < 1 or self.supplies_available < 1:
                return 

            self.beds_available -= 1 
            self.supplies_available -= 1
            new_patient = PatientRecord(pid, severity, ptype, time.time(), 0, staff_assigned=False)
            self.patients.append(new_patient)
            self.patients_treated += 1
            await self.send_web_log(behaviour, f"PACIENTE {pid} (Prio: {severity}) admitido via CNP.", "success")
            await self.send_web_status(behaviour)
            
    async def _handle_discharge(self, msg, behaviour):
        """Processa uma notificação de alta (discharge_notification) de um paciente.

        Liberta a cama e o staff para uso.
        """
        pid = msg.body
        discharge_time = time.time()
        
        async with self.admission_lock:
            try:
                patient_record = next(p for p in self.patients if p.id == pid)
                self.patients.remove(patient_record) 
                
           
                time_in_system = discharge_time - patient_record.admission_time
                self.total_discharge_time += time_in_system
                self.patients_discharged += 1
                
                self.beds_available += 1
                
                if patient_record.staff_assigned: 
                    self.staff_available += 1
                    if self.staff_available > self.staff_total:
                        self.staff_available = self.staff_total
                
                if pid in self.pending_assignments:
                    del self.pending_assignments[pid]
                
                await self.send_web_log(behaviour, f"ALTA {pid}. Camas: {self.beds_available}. Staff: {self.staff_available}", "success")
                await self.send_web_status(behaviour)

            except StopIteration:
                await self.send_web_log(behaviour, f"ERRO: Paciente {pid} nao encontrado para alta.", "error")

    async def _handle_assignment_agree(self, msg, behaviour):
        """Processa uma aceitação de atribuição (AGREE) de um DoctorAgent."""
        try:
            content = json.loads(msg.body)
            pid = content.get("patient_id") 
        except json.JSONDecodeError:
            return 
        
        async with self.admission_lock: 
            try:
                patient_record = next(p for p in self.patients if p.id == pid)
                patient_record.staff_assigned = True
                if pid in self.pending_assignments:
                    del self.pending_assignments[pid]
                await self.send_web_log(behaviour, f"AGREE do Doctor: {pid} atribuído.", "info")
            except (StopIteration, KeyError):
                pass
                
    async def _handle_assignment_refuse(self, msg, behaviour):
        """Processa uma recusa de atribuição (REFUSE) de um DoctorAgent.

        Liberta o staff que foi reservado para reatribuição.
        """
        async with self.admission_lock: 
            self.staff_available += 1 
            
            if self.staff_available > self.staff_total:
                 self.staff_available = self.staff_total
                 
            await self.send_web_log(behaviour, f"REFUSE do Doctor. Staff libertado.", "warning")
            await self.send_web_status(self) 
            
            pid_to_remove = None
            for pid, doc_jid in self.pending_assignments.items():
                if str(msg.sender) == doc_jid:
                    pid_to_remove = pid
                    break
            if pid_to_remove:
                del self.pending_assignments[pid_to_remove]
                try:
                    patient_record = next(p for p in self.patients if p.id == pid_to_remove)
                    patient_record.staff_assigned = False 
                except StopIteration:
                    pass

    async def _handle_supply_refuse(self, msg, behaviour):
        """Processa uma recusa de pedido de suprimentos (REFUSE) do SupplyAgent."""
        self.supplies_requests_pending -= 1 
        await self.send_web_log(behaviour, f"FIPA: REFUSE de Suprimentos.", "warning")

    async def _handle_supply_response(self, msg, behaviour):
        """Processa a entrega de suprimentos (INFORM) do SupplyAgent.

        Atualiza a contagem de suprimentos disponíveis.
        """
        
        try:
            amount = int(msg.body)
        except ValueError:
             try: amount = int(json.loads(msg.body).get('amount', 0))
             except: amount = 0
             
        if amount > 0:
            self.supplies_available += amount
            self.supplies_requests_pending -= 1 
            await self.send_web_log(behaviour, f"FIPA: INFORM (Reabastecido +{amount}).", "success")
            await self.send_web_status(behaviour) 

    async def _final_reject(self, pid, ambulance, behaviour: OneShotBehaviour):
        """Rejeita definitivamente um paciente quando o CNP falha (nenhum hospital pode admiti-lo)."""
        reply = Message(to=str(ambulance))
        reply.set_metadata("type", "admission_reply")
        reply.set_metadata("status", "fail")
        reply.body = f"REJECTED|{pid}"
        await behaviour.send(reply) 
        
        self.cfp_open = False
        self.cfp_patient = None
        self.patients_rejected += 1 
        await self.send_web_log(behaviour, f"CNP para {pid} falhou. Nenhuma proposta.", "error")

    async def setup(self):
        """Configura o agente e adiciona os comportamentos necessários (HospitalBehaviour, SupplyCheckBehaviour, AssignmentMonitor)."""
        print(f"[{self.display_name}] iniciado com {self.beds_total} camas.")
        self.add_behaviour(self.HospitalBehaviour())
        self.add_behaviour(self.SupplyCheckBehaviour())
        self.add_behaviour(self.AssignmentMonitor())