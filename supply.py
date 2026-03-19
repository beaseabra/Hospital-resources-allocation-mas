"""Módulo do agente de suprimentos responsável pela gestão de stock e logística de entrega.

O SupplyAgent gere um stock limitado de recursos e responde a pedidos dos hospitais.
Simula o tempo de entrega e a possibilidade de atrasos logísticos devido ao congestionamento
ou aleatoriedade, adicionando dinamismo ao ambiente.
"""

import asyncio 
import time
import random
import json

from spade.agent import Agent
from spade.behaviour import CyclicBehaviour, PeriodicBehaviour, OneShotBehaviour
from spade.message import Message

class SupplyAgent(Agent):
    
    def __init__(self, jid, password):
        """Inicializa o agente de suprimentos com stock e locks de concorrência.
        
        Args:
            jid (str): O JID do agente.
            password (str): A senha do agente.
        
        Attributes:
            display_name (str): Nome de exibição.
            stock (int): Quantidade atual de suprimentos.
            max_stock (int): Capacidade máxima de stock.
            pending_orders (list): Lista de tuplos (hospital_jid, amount, delivery_time) aguardando entrega.
            web_agent_jid (str): JID do agente web.
            stock_lock (asyncio.Lock): Lock para acesso concorrente ao stock.
            pending_orders_lock (asyncio.Lock): Lock para acesso concorrente à lista de pedidos.
            total_pedidos_recebidos (int): Contador de pedidos recebidos.
            total_pedidos_recusados (int): Contador de pedidos recusados por falta de stock.
            total_items_entregues (int): Contador de itens entregues com sucesso.
        """
        super().__init__(jid, password)
        self.display_name = jid.split("@")[0]
        self.stock = 100 
        self.max_stock = 150 
        self.pending_orders = [] 
        self.web_agent_jid = None
        
        self.stock_lock = asyncio.Lock()
        self.pending_orders_lock = asyncio.Lock()
        
        self.total_pedidos_recebidos = 0
        self.total_pedidos_recusados = 0
        self.total_items_entregues = 0

    async def send_web_log(self, behaviour, message, level="info"):
        """Envia uma mensagem de log para o dashboard web."""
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
        """Envia o estado atual (stock, pedidos pendentes) para o dashboard web."""
        if not self.web_agent_jid: return
        
        stock_atual = 0
        pedidos_pendentes = 0
        status_str = "Disponível"
        
        async with self.stock_lock: 
            stock_atual = self.stock
        async with self.pending_orders_lock:
            pedidos_pendentes = len(self.pending_orders)
            
        
        if stock_atual < 10:
            status_str = "Stock Crítico"
        elif pedidos_pendentes > 0:
            status_str = "A entregar"
        elif stock_atual == self.max_stock:
            status_str = "Stock Cheio"

        try:
            data = {
                "type": "SUPPLY_UPDATE",
                "id": "supply1", 
                "status": status_str,
                "stock": stock_atual,
                "max_stock": self.max_stock,
                "pending_orders": pedidos_pendentes
            }
            msg = Message(to=self.web_agent_jid)
            msg.body = json.dumps(data)
            await behaviour.send(msg)
        except Exception as e:
            print(f"[{self.display_name}] ERRO ao enviar status web: {e}")


    class SupplyRequestBehaviour(CyclicBehaviour):
        """Comportamento que recebe e processa pedidos de suprimentos (REQUEST) dos hospitais."""
        
        async def run(self):
            """Recebe pedidos, verifica o stock e responde com AGREE ou REFUSE."""
            msg = await self.receive(timeout=0.1)
            if not msg or not msg.body or msg.get_metadata("type") != "supply_request":
                return

            hospital_jid = str(msg.sender)
            try: amount = int(msg.body)
            except: return
            
            self.agent.total_pedidos_recebidos += 1
            await self.agent.send_web_log(self, f"REQUEST de {hospital_jid.split('@')[0]} para {amount} suprimentos.", "info")
            
            reply = Message(to=hospital_jid)
            
            stock_agora = 0 

            async with self.agent.stock_lock:
                if self.agent.stock < amount:
                    
                    self.agent.total_pedidos_recusados += 1
                    reply.set_metadata("type", "refuse") 
                    reply.body = f"STOCK_INSUFICIENTE|{self.agent.stock}"
                    await self.send(reply)
                    await self.agent.send_web_log(self, f"REFUSE (Stock Insuficiente) para {hospital_jid.split('@')[0]}.", "warning")
                    await self.agent.send_web_status(self) 
                    return 

                
                self.agent.stock -= amount
                stock_agora = self.agent.stock 
                
                
                delay = 4 + (len(self.agent.pending_orders) * 2)
                delivery_time = time.time() + delay
                
                async with self.agent.pending_orders_lock:
                    self.agent.pending_orders.append((hospital_jid, amount, delivery_time))

        
            reply.set_metadata("type", "agree") 
            reply.body = str(delay) 
            await self.send(reply)
            
            await self.agent.send_web_log(self, f"AGREE para {hospital_jid.split('@')[0]}. Entrega em {delay:.1f}s. (Stock: {stock_agora}/{self.agent.max_stock})", "info")
            await self.agent.send_web_status(self) 


    class DeliveryBehaviour(CyclicBehaviour):
        """Comportamento cíclico que monitoriza os pedidos pendentes e simula a entrega."""
        
        async def run(self):
            """Verifica se o tempo de entrega foi atingido e envia o INFORM ao hospital, com probabilidade de atraso."""
            await asyncio.sleep(0.5) 
            
            async with self.agent.pending_orders_lock:
                if not self.agent.pending_orders:
                    return
            
            now = time.time()
            something_changed = False 
            
            async with self.agent.pending_orders_lock:
                current_orders = list(self.agent.pending_orders)
                
                orders_to_remove = []
                orders_to_add = []
                
                for order in current_orders:
                    h_jid, amt, d_time = order
                    
                    if now >= d_time:
                        orders_to_remove.append(order) 
                        something_changed = True 
                        
                       
                        if random.random() < 0.1: 
                            await self.agent.send_web_log(self, f"ATRASO LOGÍSTICO: Entrega para {h_jid.split('@')[0]} adiada 5s.", "error")
                            orders_to_add.append((h_jid, amt, d_time + 5.0))
                        else:
                            
                            msg = Message(to=h_jid)
                            msg.set_metadata("type", "supply_response") 
                            msg.body = str(amt)
                            await self.send(msg)
                            
                            self.agent.total_items_entregues += amt
                            await self.agent.send_web_log(self, f"INFORM (Entregue {amt}) a {h_jid.split('@')[0]}.", "success")
                
                for order in orders_to_remove:
                    self.agent.pending_orders.remove(order)
                self.agent.pending_orders.extend(orders_to_add)


            if something_changed:
                await self.agent.send_web_status(self)
            
    class ReplenishBehaviour(PeriodicBehaviour):
        """Comportamento periódico que simula o reabastecimento automático do stock do SupplyAgent."""
        
        def __init__(self):
            
            super().__init__(period=random.uniform(50, 70)) 
            
        async def run(self):
            replenish = 30
            
            await self.agent.send_web_log(self, "A reabastecer...", "info")
            await self.agent.send_web_status(self) 
            
            async with self.agent.stock_lock:
                if self.agent.stock < self.agent.max_stock:
                    self.agent.stock = min(self.agent.max_stock, self.agent.stock + replenish)
                    await self.agent.send_web_log(self, f"🚛 REABASTECIDO (+{replenish}). Stock: {self.agent.stock}", "success")
            
            await self.agent.send_web_status(self) 

    class SendInitialStatus(OneShotBehaviour):
        """Comportamento para enviar o status inicial do stock no arranque."""
        async def run(self):
            await asyncio.sleep(1) 
            await self.agent.send_web_status(self)

    async def setup(self):
        """Configura o agente e adiciona os comportamentos necessários (SupplyRequest, Delivery, Replenish)."""
        print(f"[{self.display_name}] iniciado.")
        self.add_behaviour(self.SupplyRequestBehaviour()) 
        self.add_behaviour(self.DeliveryBehaviour())
        self.add_behaviour(self.ReplenishBehaviour())
        self.add_behaviour(self.SendInitialStatus())