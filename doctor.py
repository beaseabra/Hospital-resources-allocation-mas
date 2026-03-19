"""Módulo do agente médico responsável pelo tratamento e gestão de pacientes.

O DoctorAgent recebe pedidos de atribuição de hospitais, realiza o tratamento simulado 
(usando asyncio.sleep), e notifica o hospital sobre a alta do paciente. 
A decisão de aceitar é baseada na sua disponibilidade imediata.
"""

import spade
import asyncio
import json
from spade.message import Message
from spade.behaviour import CyclicBehaviour, OneShotBehaviour


ACL_PERFORMATIVE = "inform" 
ASSIGNMENT_REQUEST = "assignment_request" 

class DoctorAgent(spade.agent.Agent):
    
    def __init__(self, jid, password, web_agent_jid, hospital_jids, initial_status="Livre", **kwargs):
        """Inicializa o agente médico.

        Args:
            jid (str): O JID do agente.
            password (str): A senha do agente.
            web_agent_jid (str): JID do agente web.
            hospital_jids (list[str]): JIDs dos hospitais na rede (para enviar alta).
            initial_status (str): Estado inicial do doutor.
        
        Attributes:
            web_agent_jid (str): JID do agente web.
            display_name (str): Nome de exibição.
            status (str): Estado atual ('Livre', 'Ocupado').
            patient_id (str | None): ID do paciente atualmente em tratamento.
            hospital_jid (str | None): JID do hospital ao qual o paciente está ligado.
            hospital_jids (list[str]): JIDs válidos dos hospitais da rede.
            is_running (bool): Flag de controlo de execução.
        """
        super().__init__(jid, password, **kwargs)
        self.web_agent_jid = web_agent_jid
        self.display_name = jid.split("@")[0]
        self.status = initial_status
        self.patient_id = None
        self.hospital_jid = None
        self.hospital_jids = hospital_jids 
        self.is_running = False

    class SendInitialStatus(OneShotBehaviour):
        """Comportamento para enviar o status 'Livre' e log 'online' no início."""
        async def run(self):
            await self.agent.send_web_log(self, "Doutor está online.", "info")
            await self.agent.send_web_status(self, "Livre")

    async def setup(self):
        """Configura o agente e adiciona os comportamentos de escuta e status inicial."""
        self.status = "Livre" 
        self.is_running = True
        
        
        template = spade.template.Template()
        template.set_metadata("performative", ACL_PERFORMATIVE)

        self.add_behaviour(self.DoctorReceiveBehaviour(), template) 
        self.add_behaviour(self.SendInitialStatus())

    async def send_web_status(self, behaviour, status, patient_id=None):
        """Envia o estado atual ('Livre'/'Ocupado') para o dashboard web."""
        if not self.web_agent_jid: return
        
        agent_id = self.display_name 

        try:
            data = {
                "type": "DOCTOR_UPDATE",
                "id": agent_id,
                "status": status,
                "patient_id": patient_id
            }
            msg = Message(to=self.web_agent_jid)
            msg.set_metadata("performative", "inform") 
            msg.body = json.dumps(data)
            await behaviour.send(msg)
        except Exception as e:
            print(f"[{self.display_name}] ERRO ao enviar status web: {e}")

    async def send_web_log(self, behaviour, message, level="info"):
        """Envia uma mensagem de log para a timeline do dashboard web."""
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


    class DoctorReceiveBehaviour(CyclicBehaviour):
        """Comportamento cíclico que recebe e processa pedidos de atribuição dos hospitais."""
        async def run(self):
            """Recebe mensagens e delega para handle_assignment_request se for um pedido válido."""
            msg = await self.receive(timeout=1) 
            if msg:
                try:
                    content = json.loads(msg.body)
                except json.JSONDecodeError:
                    content = {}
                    
                
                if content.get("type") == ASSIGNMENT_REQUEST:
                    
                    if str(msg.sender) in self.agent.hospital_jids:
                         await self.handle_assignment_request(msg, content)
                    else:
                        await self.agent.send_web_log(self, f"Ignorando pedido de assignação de JID desconhecido: {msg.sender}", "warning")
                        
        async def handle_assignment_request(self, msg, content):
            """Processa o pedido de atribuição, decide se aceita (se Livre) ou recusa (se Ocupado)."""
            agent = self.agent
            hospital_jid = str(msg.sender)
            
            patient_id = content.get("patient_id")
            treatment_time = content.get("treatment_time", 10) 
            
            if agent.status == "Livre":
                
                await agent.send_web_log(self, f"Recebeu pedido de tratamento (Pac: {patient_id}) do {hospital_jid.split('@')[0]}. Aceitando.", "info")
                
                agent.status = "Ocupado"
                agent.patient_id = patient_id
                agent.hospital_jid = hospital_jid
                
                
                await agent.send_web_status(self, agent.status, patient_id)
                
                
                response_msg = Message(to=hospital_jid)
                response_msg.set_metadata("performative", "inform")
                response_msg.body = json.dumps({"type": "assignment_agree", "patient_id": patient_id, "doctor_jid": str(agent.jid)})
                await self.send(response_msg)
                
                
                await agent.send_web_log(self, f"INICIANDO tratamento de {treatment_time}s para Paciente {patient_id}.", "info")
                await asyncio.sleep(treatment_time)
                
                
                if not agent.is_running: return 
                
                await agent.send_web_log(self, f"Tratamento de Paciente {patient_id} CONCLUÍDO. Enviando ALTA.", "success")
                
            
                finish_msg = Message(to=hospital_jid)
                finish_msg.set_metadata("performative", "discharge_notification") 
                finish_msg.body = patient_id 
                await self.send(finish_msg)

                
                agent.status = "Livre"
                agent.patient_id = None
                agent.hospital_jid = None

                
                await agent.send_web_status(self, agent.status)
                
            else:
                
                
                await agent.send_web_log(self, f"Recebeu pedido de tratamento para {patient_id}, mas está ocupado. Enviando RECUSA.", "warning")
                
                refuse_msg = Message(to=hospital_jid)
                refuse_msg.set_metadata("type", "refuse") 
                refuse_msg.body = "BUSY" 
                await self.send(refuse_msg)