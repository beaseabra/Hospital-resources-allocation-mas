Sistema Multi-Agente de Gestão de Recursos Hospitalares e Resposta a Emergências
===============================================================================

1. Visão Geral
--------------

Este projeto implementa um sistema descentralizado multi-agente, desenvolvido em SPADE, que simula uma rede hospitalar inteligente capaz de:

- Gerir recursos críticos (camas, staff, suprimentos)
- Responder a emergências em tempo real
- Coordenar hospitais, ambulâncias, médicos e fornecedores
- Distribuir carga dinamicamente através de protocolos colaborativos
- Adaptar-se a picos repentinos de procura (surges)

O sistema utiliza comunicação P2P (peer-to-peer): nenhum agente central controla a rede.  
Toda a coordenação decorre através de mensagens ACL e do Contract Net Protocol (CNP).

---

1.1. Arquitetura Geral do Sistema
---------------------------------

Agentes incluídos:

- **HospitalAgent (hospital.py)**: gestão de camas, staff e supplies; coordenação via CNP; atribuição de pacientes a médicos; pedidos automáticos ao fornecedor.
- **AmbulanceAgent (ambulance.py)**: geração de pacientes; deteção de surges; envio para o hospital mais próximo; espera de redirecionamentos via CNP.
- **DoctorAgent (doctor.py)**: recebe pedidos de tratamento; simula cuidados; envia alta para libertar recursos.
- **SupplyAgent (supply.py)**: gere stock global; aceita pedidos; simula atrasos de entrega; reabastece automaticamente.

O sistema inclui ainda um **Dashboard Web** com visualização completa em tempo real.

---

2. Como Executar
----------------

1. Certifique-se de que instalou as dependências listadas em `requirements.txt`
2. Execute:

```
python main.py
```

3. O terminal irá mostrar:

```
Servidor Web a correr em http://localhost:8080
```

4. Abra o link no browser.

---

3. Dashboard Web
----------------

A interface web permite:

- Visualização em tempo real do estado de todos os agentes
- Timeline de eventos (Logs)
- Gráficos interativos (Chart.js): ocupação, rejeições, fluxo de pacientes, utilização de staff
- Modal de Métricas Finais com:
  - Fairness (Coeficiente Gini)
  - Admitidos, rejeitados, processados
  - Tempo médio de tratamento e transporte
  - Taxa de rejeição
  - Estatísticas de CNP
  - Consumo e entregas do SupplyAgent

---

4. Estrutura do Projeto
-----------------------

```
project/
│
├── main.py               # Coordenador e servidor WebSocket + métricas finais
├── hospital.py           # HospitalAgent + CNP + gestão de staff e supplies
├── ambulance.py          # AmbulanceAgent + surge system + routing
├── doctor.py             # DoctorAgent + tratamento e alta
├── supply.py             # SupplyAgent + entregas + atrasos + reabastecimento
│
├── dashboard.html        # Interface completa do dashboard
├── app.js                # WebSocket + UI + gráficos
├── style.css             # Estilos avançados da interface
│
└── pdoc/                 # Documentação automática
```

---

5. Funcionalidades Implementadas
--------------------------------

- Contract Net Protocol completo (CFP → Proposals → Accept/Reject → Redirect)
- Gestão inteligente de staff com reserva e recuperação
- Simulação realista de suprimentos com atrasos logísticos
- Pacientes com severidade e tempo de permanência dinâmico
- Gráficos e métricas em tempo real
- Timeline detalhada de eventos
- Métricas finais completas: fairness, ocupação, rejeições, tempos médios, load distribution

---

6. Conclusão
------------

Este projeto demonstra um MAS realista e totalmente descentralizado, com coordenação emergente entre agentes autónomos, visualização avançada e métricas detalhadas. Ideal para estudar sistemas distribuídos, resposta a emergências e gestão dinâmica de recursos.
