// ===================== WEBSOCKET (CORRIGIDO) =====================
let ws; 

// Variáveis de Controle e Estado
let occupancyChartInstance;
let flowChartInstance;
let rejectionChartInstance;
let staffUtilizationChartInstance;

let currentSimulationTime = 0;
let patientArrivals = 0;
let patientDischarges = 0;

const maxDataPoints = 30;

// Elementos Containers
const hospitalCardsContainer = document.getElementById("hospital-cards-container");
const doctorCardsContainer = document.getElementById("doctor-cards-container");
const ambulanceCardsContainer = document.getElementById("ambulance-cards-container");
const supplyCardsContainer = document.getElementById("supply-cards-container");
const timelineDisplay = document.getElementById("timeline-display");


// ===================== FUNÇÕES UTILITÁRIAS =====================

function setStatusClasses(element, status) {
    element.classList.remove('status-available', 'status-busy', 'status-critical', 'status-wait', 'status-alert');

    if (status === "Livre" || status === "Disponível" || status.includes("Stock Cheio") || status === "NORMAL") {
        element.classList.add('status-available');
    }
    else if (status === "Ocupado" || status.includes("Em Trânsito") || status.includes("A entregar")) {
        element.classList.add('status-busy');
    }
    else if (status.includes("CNP") || status.includes("aguardar") || status.includes("A contactar") || status === "ALERTA") {
        element.classList.add('status-wait', 'status-alert');
    }
    else if (status.includes("Crítico") || status.includes("COLAPSO")) {
        element.classList.add('status-critical');
    }
}

const togglePanel = (panelId, otherPanelId) => {
    const panel = document.getElementById(panelId);
    const otherPanel = document.getElementById(otherPanelId);

    if (!panel || !otherPanel) return false;

    panel.classList.toggle("hidden");
    otherPanel.classList.add("hidden");

    return panel.classList.contains("hidden");
};


// ===================== POPUPS =====================

// Abre popup
function openModal(id) {
    document.getElementById(id)?.classList.remove("hidden");
}

// Fecha popup
function closeModal(id) {
    document.getElementById(id)?.classList.add("hidden");
}


// ===================== CRIAÇÃO DE CARDS =====================

const getAgentId = (type, index) => `${type.toLowerCase()}${index}`;

function createHospitalCards(count, beds, staff, supplies) {
    let html = "";
    for (let i = 1; i <= count; i++) {
        const id = getAgentId("Hospital", i);

        html += `
            <div id="${id}" class="card">
                <h3 class="card-title flex items-center">
                    <i data-lucide="hospital" class="w-5 h-5 inline mr-2 text-red-500"></i>
                    Hospital ${i}
                </h3>

                <div class="grid grid-cols-3 gap-3 text-sm mt-3">
                    <div class="resource-box">
                        <div class="resource-icon bg-indigo-900/50"><i data-lucide="bed" class="w-4 h-4"></i></div>
                        <p class="resource-label">Leitos</p>
                        <span id="${id}-beds" class="resource-value font-bold text-indigo-400">${beds}/${beds}</span>
                    </div>

                    <div class="resource-box">
                        <div class="resource-icon bg-yellow-900/50"><i data-lucide="user" class="w-4 h-4"></i></div>
                        <p class="resource-label">Staff</p>
                        <span id="${id}-staff" class="resource-value font-bold text-yellow-400">${staff}/${staff}</span>
                    </div>

                    <div class="resource-box">
                        <div class="resource-icon bg-green-900/50"><i data-lucide="syringe" class="w-4 h-4"></i></div>
                        <p class="resource-label">Suprimentos</p>
                        <span id="${id}-supplies" class="resource-value font-bold text-green-400">${supplies}</span>
                    </div>
                </div>
            </div>
        `;
    }
    hospitalCardsContainer.innerHTML = html;
}

function createDoctorCards(count) {
    let html = "";
    for (let i = 1; i <= count; i++) {
        const id = getAgentId("Doctor", i);

        html += `
            <div id="${id}" class="card p-3 flex items-center justify-between">
                <div>
                    <strong><i data-lucide="stethoscope" class="w-4 h-4 inline mr-2"></i>Doutor ${i}</strong>
                    <p id="${id}-patient" class="text-xs text-gray-400"></p>
                </div>
                <p id="${id}-status" class="status-badge status-available">Livre</p>
            </div>
        `;
    }
    doctorCardsContainer.innerHTML = html;
}

function createAmbulanceCards(count) {
    let html = "";
    for (let i = 1; i <= count; i++) {
        const id = getAgentId("Ambulance", i);

        html += `
            <div id="${id}" class="card p-3 flex items-center justify-between">
                <div>
                    <strong><i data-lucide="ambulance" class="w-4 h-4 inline mr-2"></i>Ambulância ${i}</strong>
                    <p class="text-xs text-gray-400 mt-1">
                        <i data-lucide="map-pin" class="w-3 h-3 inline mr-1 text-indigo-400"></i>
                        Destino: <span id="${id}-target">N/A</span>
                    </p>
                    <p id="${id}-patient" class="text-xs text-gray-400 mt-1"></p> 
                </div>

                <p id="${id}-status" class="status-badge status-available">Livre</p>
            </div>
        `;
    }

    ambulanceCardsContainer.innerHTML = html;
}

function createSupplyCard() {
    supplyCardsContainer.innerHTML = `
        <div id="supply1" class="card p-4">
            <h3 class="card-title flex items-center">
                <i data-lucide="factory" class="w-5 h-5 inline mr-2"></i>Fornecedor
            </h3>

            <div class="grid grid-cols-2 gap-2 text-sm mt-3">
                <p>Stock: <span id="supply1-stock">100/150</span></p>
                <p>Pendentes: <span id="supply1-pending">0</span></p>
            </div>

            <p id="supply1-status" class="text-center status-badge status-available mt-3">Disponível</p>
        </div>
    `;
}


// ===================== UPDATES DE AGENTES =====================

function updateHospitalCard(data) {
    const beds = document.getElementById(`${data.id}-beds`);
    const staff = document.getElementById(`${data.id}-staff`);
    const supplies = document.getElementById(`${data.id}-supplies`);

    if (beds) beds.textContent = `${data.beds}/${data.total_beds}`;
    if (staff) staff.textContent = `${data.staff}/${data.total_staff}`;
    if (supplies) supplies.textContent = data.supplies;
}

function updateDoctorCard(data) {
    const status = document.getElementById(`${data.id}-status`);
    const patient = document.getElementById(`${data.id}-patient`);

    if (status) status.textContent = data.status;

    if (patient && data.patient_id) {
        // 1. REGEX para extrair o ID único do paciente
        const idRegex = /AMBULANCE(\d+)_(\d+)/;
        const match = data.patient_id.match(idRegex);
        
        let patientNumber = data.patient_id;

        if (match) {
            patientNumber = match[2];
        } 

        // 2. Novo HTML formatado (REMOVIDO: Fonte/Origem)
        patient.innerHTML = `
            <span class="text-gray-300 text-xs flex items-center">
                <i data-lucide="user" class="w-3 h-3 inline mr-1 text-red-400"></i> Paciente 
                <strong class="text-red-400 mx-1">#${patientNumber}</strong> 
            </span>
        `;
    } else if (patient) {
        patient.innerHTML = "";
    }

    if (status) setStatusClasses(status, data.status);
}

function updateAmbulanceCard(data) {
    const status = document.getElementById(`${data.id}-status`);
    const target = document.getElementById(`${data.id}-target`);
    const patientDisplay = document.getElementById(`${data.id}-patient`); // Novo elemento para o paciente

    if (status) status.textContent = data.status;
    if (target) target.textContent = data.target || "N/A";

    // Lógica para mostrar o paciente
    if (patientDisplay && data.patient_id) {
        // 1. REGEX para extrair o ID único do paciente
        const idRegex = /AMBULANCE(\d+)_(\d+)/;
        const match = data.patient_id.match(idRegex);
        
        let patientNumber = data.patient_id;

        if (match) {
            patientNumber = match[2];
        } 

        // 2. Novo HTML formatado (REMOVIDO: Fonte/Origem)
        patientDisplay.innerHTML = `
            <span class="text-gray-300 text-xs flex items-center">
                <i data-lucide="user" class="w-3 h-3 inline mr-1 text-pink-400"></i> 
                Paciente 
                <strong class="text-pink-400 mx-1">#${patientNumber}</strong> 
            </span>
        `;
    } else if (patientDisplay) {
        patientDisplay.innerHTML = ""; // Limpa se não houver paciente
    }


    if (status) setStatusClasses(status, data.status);
}

function updateSupplyCard(data) {
    const stock = document.getElementById("supply1-stock");
    const pending = document.getElementById("supply1-pending");
    const status = document.getElementById("supply1-status");

    if (stock) stock.textContent = `${data.stock}/${data.max_stock}`;
    if (pending) pending.textContent = data.pending_orders;
    if (status) status.textContent = data.status;

    if (status) setStatusClasses(status, data.status);
}


// ===================== GRÁFICOS =====================

function initCharts() {
    if (occupancyChartInstance) occupancyChartInstance.destroy();
    if (flowChartInstance) flowChartInstance.destroy();
    if (rejectionChartInstance) rejectionChartInstance.destroy();
    if (staffUtilizationChartInstance) staffUtilizationChartInstance.destroy();

    const occCtx = document.getElementById("occupancyChart")?.getContext("2d");
    if (occCtx) {
        occupancyChartInstance = new Chart(occCtx, {
            type: "line",
            data: { labels: [], datasets: [{ label: "Ocupação (%)", data: [] }] },
            options: { responsive: true }
        });
    }

    const flowCtx = document.getElementById("flowChart")?.getContext("2d");
    if (flowCtx) {
        flowChartInstance = new Chart(flowCtx, {
            type: "bar",
            data: {
                labels: ["Chegadas", "Altas"],
                datasets: [{
                    data: [0, 0],
                    backgroundColor: ["#ff6384", "#36a2eb"]
                }]
            },
            options: { responsive: true }
        });
    }

    const rejCtx = document.getElementById("rejectionChart")?.getContext("2d");
    if (rejCtx) {
        rejectionChartInstance = new Chart(rejCtx, {
            type: "line",
            data: { labels: [], datasets: [{ label: "Rejeição (%)", data: [] }] },
            options: { responsive: true }
        });
    }

    const staffCtx = document.getElementById("staffUtilizationChart")?.getContext("2d");
    if (staffCtx) {
        staffUtilizationChartInstance = new Chart(staffCtx, {
            type: "line",
            data: { labels: [], datasets: [{ label: "Utilização Staff (%)", data: [] }] },
            options: { responsive: true }
        });
    }
}

function updateCharts(data) {
    if (!occupancyChartInstance || !flowChartInstance) return;

    currentSimulationTime = data.elapsed_time;

    const add = (chart, value) => {
        chart.data.labels.push(currentSimulationTime);
        chart.data.datasets[0].data.push(value);
        
        // Mantém apenas os últimos 30 pontos de dados
        if (chart.data.labels.length > maxDataPoints) {
            chart.data.labels.shift();
            chart.data.datasets[0].data.shift();
        }
        
        chart.update('none');
    };

    add(occupancyChartInstance, data.avg_occupancy);
    add(rejectionChartInstance, data.rejection_rate);
    add(staffUtilizationChartInstance, data.staff_utilization);

    flowChartInstance.data.datasets[0].data = [patientArrivals, patientDischarges];
    flowChartInstance.update('none');
}


// ===================== REAL-TIME METRICS =====================

function updateRealTimeMetrics(data) {
    document.getElementById("metric-occupancy").textContent = `${data.avg_occupancy}%`;
    document.getElementById("metric-active-emergencies").textContent = data.active_emergencies;
    document.getElementById("metric-free-ambulances").textContent = data.free_ambulances;
    document.getElementById("metric-critical-stock").textContent = data.critical_stock_hospitals;
    document.getElementById("metric-avg-cnp-time").textContent = data.avg_cnp_time;
    document.getElementById("metric-staff-utilization").textContent = `${data.staff_utilization}%`;

    timelineDisplay.textContent = `${Math.floor(data.elapsed_time)}s / ${data.duration}s`;

    const st = document.getElementById("metric-network-status");
    st.textContent = data.network_status;
    setStatusClasses(st, data.network_status);
}


// ===================== LOGS E AUTO-SCROLL (CORRIGIDO!) =====================

function addLogEntry(message, level = "info") {
    const colors = {
        success: "text-green-400",
        error: "text-red-400",
        warning: "text-yellow-400",
        info: "text-blue-400"
    };

    const logTimeline = document.getElementById("log-timeline");
    const logTimelineContainer = document.getElementById("log-timeline-container"); // O contentor com scroll

    // 1. Adicionar o novo evento
    logTimeline.innerHTML += `
        <div class="text-sm ${colors[level]}">
            [${new Date().toLocaleTimeString()}] ${message}
        </div>
    `;

    // 2. FORÇAR O SCROLL AUTOMÁTICO
    // Isto irá mover a barra de scroll para a sua posição mais baixa (scrollHeight)
    if (logTimelineContainer) {
        logTimelineContainer.scrollTop = logTimelineContainer.scrollHeight;
    }
}


// ===================== MÉTRICAS FINAIS (APELATIVO!) =====================

function renderMetrics(m) {
    document.getElementById("metrics-content").innerHTML = `
        
        <div class="p-5 rounded-2xl bg-gray-800 shadow-xl border border-indigo-700/50">
            <h3 class="text-xl mb-4 font-semibold text-indigo-400">Geral e Desempenho</h3>
            
            <div class="mb-5 p-3 rounded-xl bg-indigo-900/40 border-l-4 border-indigo-400">
                <p class="text-xs text-gray-400 mb-1">MÉTRICA DE JUSTIÇA (FAIRNESS - Gini)</p>
                <span class="text-4xl font-extrabold text-indigo-300">
                    ${m.fairness}
                </span>
            </div>

            <div class="grid grid-cols-2 gap-3 text-sm">
                <div>
                    <p class="text-gray-400">Processados</p>
                    <span class="text-lg font-bold text-gray-200">${m.processed}</span>
                </div>
                <div>
                    <p class="text-gray-400">Admitidos</p>
                    <span class="text-lg font-bold text-green-400">${m.admitted}</span>
                </div>
            </div>
            <div class="mt-3">
                <p class="text-gray-400">Rejeitados</p>
                <span class="text-lg font-bold text-red-400">${m.rejected}</span>
            </div>
        </div>

        <div class="p-5 rounded-2xl bg-gray-800 shadow-xl border border-red-700/50">
            <h3 class="text-xl mb-4 font-semibold text-red-400">Tempos e Emergência</h3>

            <div class="mb-5 p-3 rounded-xl bg-red-900/40 border-l-4 border-red-400">
                <p class="text-xs text-gray-400 mb-1">TAXA DE REJEIÇÃO</p>
                <span class="text-4xl font-extrabold text-red-300">
                    ${m.rejection_rate_final}%
                </span>
            </div>

            <div class="grid grid-cols-2 gap-3 text-sm">
                <div>
                    <p class="text-gray-400">Tratamento (Média)</p>
                    <span class="text-lg font-bold text-yellow-400">${m.avg_treat}s</span>
                </div>
                <div>
                    <p class="text-gray-400">Transporte (Média)</p>
                    <span class="text-lg font-bold text-yellow-400">${m.avg_trans}s</span>
                </div>
            </div>
            <div class="mt-3">
                 <p class="text-gray-400">CNP Final (Média)</p>
                 <span class="text-lg font-bold text-yellow-400">${m.avg_cnp_time_final}s</span>
            </div>
        </div>

        <div class="p-5 rounded-2xl bg-gray-800 shadow-xl border border-pink-700/50">
            <h3 class="text-xl mb-4 font-semibold text-pink-400">Utilização de Recursos</h3>
            
            <div class="mb-5 p-3 rounded-xl bg-pink-900/40 border-l-4 border-pink-400">
                <p class="text-xs text-gray-400 mb-1">UTILIZAÇÃO MÉDIA DE STAFF</p>
                <span class="text-4xl font-extrabold text-pink-300">
                    ${m.staff_utilization_final}%
                </span>
            </div>

            <p class="text-gray-400">CNP's Iniciados</p>
            <span class="text-lg font-bold text-gray-200">${m.cnp_total_initiated}</span>
        </div>

        <div class="p-5 rounded-2xl bg-gray-800 shadow-xl border border-green-700/50">
            <h3 class="text-xl mb-4 font-semibold text-green-400">Logística de Suprimentos</h3>
            
            <p class="text-gray-400">Stock Final</p>
            <span class="text-3xl font-bold text-green-300 mb-4 inline-block">
                ${m.supply_final_stock}
            </span>

            <div class="grid grid-cols-2 gap-3 text-sm">
                <div>
                    <p class="text-gray-400">Pedidos Recebidos</p>
                    <span class="text-lg font-bold text-gray-200">${m.supply_received}</span>
                </div>
                <div>
                    <p class="text-gray-400">Pedidos Recusados</p>
                    <span class="text-lg font-bold text-red-400">${m.supply_refused}</span>
                </div>
            </div>
            <div class="mt-3">
                <p class="text-gray-400">Itens Entregues</p>
                <span class="text-lg font-bold text-gray-200">${m.supply_delivered}</span>
            </div>
        </div>
    `;
}


// ===================== WEBSOCKET HANDLER E INICIALIZAÇÃO =====================

function connectWebSocket() {
    // Definir o protocolo (ws ou wss) consoante o URL da página
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    
    // CORREÇÃO: Criação da nova conexão com o protocolo correto.
    ws = new WebSocket(`${protocol}//localhost:8080/ws`);

    ws.onopen = () => {
        document.getElementById("start-button").textContent = "Iniciar Simulação";
        document.getElementById("start-button").disabled = false;
        addLogEntry("Conexão ao servidor estabelecida.", "success");
    };

    ws.onclose = () => {
        document.getElementById("start-button").textContent = "Aguardando...";
        document.getElementById("start-button").disabled = true;
        addLogEntry("Conexão ao servidor perdida. Tentando reconectar...", "error");
        setTimeout(connectWebSocket, 2000);
    };

    // CORREÇÃO: O 'onmessage' vai aqui, ligado ao objeto 'ws' que acabou de ser criado.
    ws.onmessage = (ev) => {
        const data = JSON.parse(ev.data);

        switch (data.type) {
            case "REAL_TIME_METRICS":
                updateRealTimeMetrics(data);
                updateCharts(data);
                break;

            case "HOSPITAL_UPDATE":
                updateHospitalCard(data);
                break;

            case "DOCTOR_UPDATE":
                updateDoctorCard(data);
                break;

            case "AMBULANCE_UPDATE":
                updateAmbulanceCard(data);
                break;

            case "SUPPLY_UPDATE":
                updateSupplyCard(data);
                break;

            case "LOG":
                addLogEntry(data.message, data.level);
                if (data.message.includes("ALTA")) patientDischarges++;
                if (data.message.includes("ACEITE")) patientArrivals++;
                break;

            case "SIMULATION_END":
                renderMetrics(data.metrics);
                // A métrica só abre no click do botão.
                addLogEntry("Simulação terminada. As Métricas Finais estão prontas.", "success");
                break;
        }

        lucide.createIcons();
    };
}

function startSimulation() {
    const config = {
        type: "START_SIMULATION",
        // Certifica-se de que os valores são lidos corretamente dos inputs
        duration: Number(document.getElementById("sim_duration").value),
        num_ambulances: Number(document.getElementById("num_ambulances").value),
        num_hospitals: Number(document.getElementById("num_hospitals").value),
        num_doctors: Number(document.getElementById("num_doctors").value),
        default_beds: Number(document.getElementById("default_beds").value),
        default_staff: Number(document.getElementById("default_staff").value),
        default_supplies: Number(document.getElementById("default_supplies").value),
        initial_supply_stock: Number(document.getElementById("initial_supply_stock").value)
    };

    ws.send(JSON.stringify(config));

    document.getElementById("config-screen").classList.add("hidden");
    document.getElementById("dashboard-screen").classList.remove("hidden");

    initCharts();

    // Cria os cards iniciais com base na configuração
    createHospitalCards(config.num_hospitals, config.default_beds, config.default_staff, config.default_supplies);
    createDoctorCards(config.num_doctors);
    createAmbulanceCards(config.num_ambulances);
    createSupplyCard();

    lucide.createIcons();
}


document.addEventListener("DOMContentLoaded", () => {

    document.getElementById("metrics-button")?.addEventListener("click", () => {
        openModal("metrics-modal");
    });

    document.getElementById("charts-button")?.addEventListener("click", () => {
        openModal("charts-modal");
    });

    document.querySelectorAll(".modal-close").forEach(btn => {
        btn.addEventListener("click", () => {
            closeModal(btn.dataset.target);
        });
    });
    
    // LISTENER: Botão de Voltar para Configuração
    document.getElementById("back-to-config-button")?.addEventListener("click", () => {
        document.getElementById("dashboard-screen").classList.add("hidden");
        document.getElementById("config-screen").classList.remove("hidden");
        
        // Reinicia a conexão para que o botão "Iniciar" mostre "A conectar ao servidor..."
        connectWebSocket(); 
    });


    // CORREÇÃO: Listener do botão de início
    document.getElementById("start-button")?.addEventListener("click", startSimulation);

    // Conecta o WebSocket quando o DOM estiver pronto
    connectWebSocket();
    lucide.createIcons();
});