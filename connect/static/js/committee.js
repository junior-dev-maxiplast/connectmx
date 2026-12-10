/* Comitê Comercial do Dashes (telas tiqueue/maxisys/committee_*.html; regras em tiqueue/committee.py).

   Painel em mini abas, como a planilha: o painel dos 9 indicadores (status, justificativa, ação e o mês
   corrente); uma aba por indicador (cards, gráfico de colunas dos 3 anos com a linha da meta, tabela,
   definição, justificativa e o que explica o mês); "Dados" (todas as séries mês a mês) e o roteiro.
   Ações e decisões: a lista do comitê. Top 100 clientes. Metas e dados. Todo cartão abre os registros
   (MXDrill: botão direito, toque longo, ⋯ ou o selo "Expandir dados"). */
(() => {
    'use strict';

    const L = window.MXLive;
    const D = window.MXDrill;
    if (!L || !D) return;
    const fmt = L.fmt;
    const byId = (id) => document.getElementById(id);
    const read = (id) => { const node = byId(id); return node ? JSON.parse(node.textContent) : null; };
    const config = read('cmConfig') || {};
    const SHORT = L.MONTHS_SHORT;
    const NAMES = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'];

    // ------------------------------------------------------------------ formatos
    const numberFormat = (digits) => new Intl.NumberFormat('pt-BR', { minimumFractionDigits: digits, maximumFractionDigits: digits });
    const N0 = numberFormat(0);
    const N1 = numberFormat(1);
    const N2 = numberFormat(2);
    const finite = (value) => value != null && Number.isFinite(value);
    const tons = (kg) => {
        if (!finite(kg)) return '–';
        const abs = Math.abs(kg);
        if (abs >= 100000) return `${N0.format(kg / 1000)} t`;
        if (abs >= 1000) return `${N1.format(kg / 1000)} t`;
        return `${N0.format(kg)} kg`;
    };
    const pct = (value, digits = 1) => (finite(value) ? fmt.pct(value, digits) : '–');
    const signedPct = (value) => (finite(value) ? fmt.signedPct(value) : '–');
    const money = (value) => (finite(value) ? fmt.money(value) : '–');
    const moneyFull = (value) => (finite(value) ? fmt.moneyFull(value) : '–');
    function show(unit, value, full) {
        if (!finite(value)) return '–';
        if (unit === 'money') return full ? moneyFull(value) : money(value);
        if (unit === 'kg') return full ? `${N0.format(value)} kg` : tons(value);
        if (unit === 'price') return `R$ ${N2.format(value)}/kg`;
        return Number.isInteger(value) ? N0.format(value) : N1.format(value);
    }
    const dateText = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : '–');
    const TONE = { no_alvo: 'good', atencao: 'warn', abaixo: 'bad', sem_meta: 'info', sem_dado: 'muted', andamento: 'info' };

    // ------------------------------------------------------------------ DOM e servidor
    function h(tag, className, text, parent) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text != null) node.textContent = text;
        if (parent) parent.appendChild(node);
        return node;
    }
    const badge = (tone, text, parent) => h('span', `mx-badge is-${tone}`, text, parent);
    const csrf = () => { const input = document.querySelector('input[name="csrfmiddlewaretoken"]'); return input ? input.value : ''; };
    async function postJSON(url, payload) {
        let response;
        try {
            response = await fetch(url, {
                method: 'POST', credentials: 'same-origin', body: JSON.stringify(payload),
                headers: { 'Content-Type': 'application/json', Accept: 'application/json', 'X-CSRFToken': csrf() },
            });
        } catch (error) {
            throw new Error('Sem conexão com o servidor. Confira a rede e tente de novo.');
        }
        let data = {};
        try { data = await response.json(); } catch (error) { data = {}; }
        if (!response.ok || data.error) throw new Error(data.error || `O servidor respondeu ${response.status}.`);
        return data;
    }
    const setStatus = (node, text, tone) => {
        if (!node) return;
        node.textContent = text || '';
        node.className = `cm-status-text${tone ? ` is-${tone}` : ''}`;
    };

    // Card de indicador no padrão MaxiSys (rótulo, valor, rodapé) com "Expandir dados".
    function tile(parent, spec) {
        const card = h('article', 'mx-card mx-reveal', null, parent);
        if (spec.accent) card.style.setProperty('--mx-kpi-accent', `var(${spec.accent})`);
        const label = h('div', 'mx-kpi-label', spec.label, card);
        if (spec.help) label.appendChild(helpButton(spec.help, spec.label));
        const value = h('div', `mx-kpi-value${spec.tone ? ` cm-tone-${spec.tone}` : ''}`, spec.value, card);
        if (spec.title) value.title = spec.title;
        if (spec.foot) h('div', 'mx-kpi-foot', spec.foot, card);
        if (spec.drill || spec.actions) D.kpi(card, { drill: spec.drill || null, canDrill: spec.canDrill || null, actions: spec.actions || null });
        return card;
    }
    const listResult = (title, subtitle, columns, rows, empty) => ({
        title, subtitle, summary: [{ label: 'Itens', value: N0.format(rows.length) }],
        sections: [{ key: 'itens', label: title, columns, rows, empty: empty || 'Nada para mostrar.' }],
    });

    // Tabela de card: colunas {label, num, className}; células texto ou nó; linha com data-mx-index.
    function drawTable(container, columns, rows, options = {}) {
        container.replaceChildren();
        if (!rows.length) { h('p', 'mx-empty-note', options.empty || 'Nada para mostrar.', container); return null; }
        const table = h('table', `mx-table mx-table-compact cm-table${options.className ? ` ${options.className}` : ''}`, null, container);
        const head = h('tr', null, null, h('thead', null, null, table));
        columns.forEach((column) => {
            const th = h('th', [column.num ? 'is-num' : '', column.className || ''].filter(Boolean).join(' ') || null, column.label, head);
            if (column.title) th.title = column.title;
            if (column.help) th.appendChild(helpButton(column.help, column.label));
        });
        const body = h('tbody', null, null, table);
        rows.forEach((row, index) => {
            const tr = h('tr', [row.className || '', options.clickable ? 'is-clickable' : ''].filter(Boolean).join(' ') || null, null, body);
            tr.setAttribute('data-mx-index', row.index != null ? row.index : index);
            if (options.clickable) tr.tabIndex = 0;
            row.cells.forEach((cell, position) => {
                const column = columns[position];
                const spec = cell != null && typeof cell === 'object' && !(cell instanceof Node) ? cell : { content: cell };
                const td = h('td', [column.num ? 'is-num' : '', spec.className || '', column.className || ''].filter(Boolean).join(' ') || null, null, tr);
                if (spec.index != null) td.setAttribute('data-mx-index', spec.index);
                if (spec.title) td.title = spec.title;
                const content = spec.content;
                if (content instanceof Node) td.appendChild(content);
                else td.textContent = content == null ? '–' : String(content);
                if (spec.sub) h('span', 'mx-cell-sub', spec.sub, td);
                if (spec.help) td.appendChild(helpButton(spec.help, typeof spec.content === 'string' ? spec.content : ''));
            });
        });
        if (options.footer) {
            const foot = h('tr', null, null, h('tfoot', null, null, table));
            options.footer.forEach((cell, position) => h('td', columns[position].num ? 'is-num' : null, cell == null ? '' : String(cell), foot));
        }
        return table;
    }
    function onRows(container, handler) {
        const run = (event) => {
            if (event.target.closest('a, button, input, textarea, select')) return;
            const tr = event.target.closest('tr[data-mx-index]');
            if (!tr || !container.contains(tr) || !tr.classList.contains('is-clickable')) return;
            if (event.type === 'keydown') event.preventDefault();
            handler(Number(tr.getAttribute('data-mx-index')), event);
        };
        container.addEventListener('click', run);
        container.addEventListener('keydown', (event) => { if (event.key === 'Enter') run(event); });
    }

    // ------------------------------------------------------------------ "?" dos campos calculados
    /* Botão "?" ao lado do cabeçalho de cada coluna (ou card) calculado: abre um balão com a conta que chega
       naquele valor. Os textos usam o ano, o mês e a tolerância da tela (helpContext). */
    const helpContext = (() => {
        const year = Number(config.year) || new Date().getFullYear();
        const month = Number(config.month) || 12;
        return {
            year, prev: year - 1, prev2: year - 2, monthName: NAMES[month - 1], monthShort: SHORT[month - 1].toLowerCase(),
            tolerance: finite(config.tolerance) ? `${N1.format(config.tolerance * 100).replace(',0', '')}%` : '5%', indicator: 'faturamento', indicatorTab: 'Faturamento',
        };
    })();
    const COMPOSITION_RULE = {
        faturamento: 'Soma do faturamento das notas do item no mês (valor bruto dos itens menos a parte devolvida).',
        peso: 'Soma do peso líquido das notas do item no mês, menos a devolução.',
        positivacao: 'Grupos de clientes (raiz do CNPJ) que compraram no item no mês; um grupo que compra de várias famílias, representantes ou unidades conta em cada um.',
        novos: 'Grupos que fizeram a primeira compra no mês, contados onde compraram.',
        reativacao: 'Grupos que voltaram a comprar no mês depois de 3 meses ou mais sem comprar, contados onde compraram na volta.',
        perdidos: 'Grupos que completaram 3 meses sem compra no mês, contados onde compraram pela última vez (3 meses antes).',
        pedidos: 'Pedidos distintos (empresa, filial e número) com nota do item no mês; um pedido com itens de duas famílias conta nas duas.',
        ticket: 'Faturamento do item ÷ pedidos do item no mês.',
        preco: 'Faturamento do item ÷ peso do item no mês.',
    };
    // O pedido ao lado do faturado: o valor e o peso originais dos pedidos das notas do mês.
    const ORDER_LABEL = { faturamento: 'Valor do pedido', peso: 'Peso do pedido' };
    const ORDER_RULE = [
        'O pedido das notas do mês: no mês da nota e no mesmo recorte do faturamento (o filtro de filial vale igual).',
        'Valor = quantidade pedida × preço unitário do item do pedido, sem IPI (a mesma base do valor bruto da nota). Peso = quantidade pedida × peso líquido do cadastro do produto (sem peso no cadastro, o peso por unidade da própria nota).',
        'Item faturado em várias notas (ou meses): o pedido é rateado pela quantidade de cada nota ÷ (quantidade já faturada do item + saldo em aberto). O valor original entra uma vez só e o saldo cancelado fica nele.',
        'A devolução sai como no faturamento. Nota sem item de pedido não tem valor de pedido. Não tem meta nem status.',
    ];
    const HELP = {
        pedido: () => ({ title: 'Valor e peso do pedido', lines: ORDER_RULE }),
        serie_pedido: () => ({ title: 'Faturado × pedido', lines: ['Real do mês ÷ pedido das notas do mês − 1; no acumulado, real acumulado ÷ pedido acumulado − 1.',
            'Positivo: faturou mais do que foi pedido (tolerância de entrega ou preço); negativo: faturou menos (saldo cancelado ou ainda em aberto).'] }),
        comp_order: () => ({ title: 'Pedido no item', lines: ['O pedido das notas do item no mês (valor ou peso original, rateado pelo que cada nota faturou), na mesma base do faturado.', ...ORDER_RULE.slice(1, 2)] }),
        top_order: (c) => ({ title: 'Pedido', lines: [`O pedido das notas do grupo de janeiro até ${c.monthName} de ${c.year}: valor e peso originais, rateados pelo que cada nota faturou.`, ...ORDER_RULE.slice(1, 3)] }),
        real_mes: () => ({ title: 'Real do mês', lines: [
            'Calculado das notas de venda do ERP no mês, no recorte do orçamento: empresa 1, grupos de produto com meta, sem ISOLAX e sem os clientes do grupo.',
            'Faturamento = valor bruto dos itens menos a parte devolvida, na base da meta do ano (mostrada no topo da tela) · Peso = peso líquido menos a parte devolvida.',
            'Positivação = grupos de clientes (raiz do CNPJ ou CPF) com faturamento · Pedidos = pedidos com nota no mês · Ticket = faturamento ÷ pedidos · Preço = faturamento ÷ peso.',
            'Novos, reativação e perdidos seguem as regras de clientes do rodapé "Como os números são calculados".',
            'Mês fechado (cadeado): o valor da foto do fechamento.'] }),
        meta_mes: () => ({ title: 'Meta do mês', lines: [
            'Faturamento e peso: o orçamento do ano (Metas de Vendas/USU_TORCMET ou o orçamento do PBIX); nos meses sem ele, a meta digitada no "Preencher".',
            'Positivação, novos, reativação, perdidos e pedidos: digitadas em "Metas e dados" ou no "Preencher".',
            'Ticket = meta de faturamento ÷ meta de pedidos · Preço = meta de faturamento ÷ meta de peso.',
            'Meta vazia ou zero: o status fica "Sem meta".'] }),
        rm: () => ({ title: 'R/M: real ÷ meta', lines: [
            'R/M = real ÷ meta − 1.', 'Ex.: real de 110 contra meta de 100 → +10%; real de 95 contra meta de 100 → −5%.',
            'Verde quando está a favor. Nos clientes perdidos, quanto menor, melhor: negativo é bom.'] }),
        vs_ano: (c) => ({ title: `Contra ${c.prev}`, lines: [`Real do mês ÷ real do mesmo mês de ${c.prev} − 1.`, 'Mostra o crescimento sobre o ano anterior, sem depender da meta.'] }),
        real_acum: (c) => ({ title: 'Real acumulado', lines: [
            `De janeiro até ${c.monthName} de ${c.year}.`, 'Soma dos meses: faturamento, peso, novos, reativação e pedidos.',
            'Média dos meses: positivação e perdidos (como na planilha).', 'Razão das somas: ticket = Σ faturamento ÷ Σ pedidos; preço = Σ faturamento ÷ Σ peso.',
            'Fica em branco se algum mês do período não tem valor.'] }),
        meta_acum: () => ({ title: 'Meta acumulada', lines: [
            'As metas de janeiro até o mês, com a mesma regra do real: soma, média ou razão das somas.', 'Só aparece quando todos os meses do período têm meta.'] }),
        rm_acum: () => ({ title: 'R/M acumulado', lines: ['Real acumulado ÷ meta acumulada − 1.'] }),
        acum_vs: (c) => ({ title: `Acumulado contra ${c.prev}`, lines: [`Real acumulado ÷ acumulado do mesmo período de ${c.prev} (janeiro a ${c.monthName}) − 1.`] }),
        status: (c) => ({ title: 'Status', lines: [
            `Pela R/M do mês e a tolerância de "Atenção" (${c.tolerance}, em "Metas e dados"):`,
            'No alvo: R/M ≥ 0 (nos perdidos, ≤ 0) · Atenção: abaixo da meta, até a tolerância (inclusive) · Abaixo: além da tolerância.',
            'Sem meta: o mês não tem meta · Em andamento: mês corrente, ainda aberto · Sem dado: não há real.',
            'A justificativa é obrigatória em "Abaixo" e "Atenção". Mês fechado: fica o status do fechamento.'] }),
        acum_col: (c) => ({ title: `Acumulado até ${c.monthShort}`, lines: [
            'De janeiro até o mês de análise, em cada linha: soma, média (positivação e perdidos) ou razão das somas (ticket e preço).',
            'Nas linhas de variação: o acumulado de uma linha ÷ o da outra − 1, no mesmo período.'] }),
        serie_rm: () => ({ title: 'R/M', lines: ['Real do ano ÷ meta − 1, mês a mês; no acumulado, real acumulado ÷ meta acumulada − 1.'] }),
        serie_yy: (c) => ({ title: `${c.year} × ${c.prev}`, lines: [`Real de ${c.year} ÷ real de ${c.prev} − 1, mês a mês e no acumulado (mesmo período).`] }),
        serie_prev: (c) => ({ title: `${c.prev} × ${c.prev2}`, lines: [`Real de ${c.prev} ÷ real de ${c.prev2} − 1, mês a mês e no acumulado (mesmo período).`] }),
        filial: () => ({ title: 'Filtro de filial', lines: [
            'Filial = unidade do orçamento (a "FILIAL ORÇ" do painel Orçamento): cada nota cai numa só, pela família, o grupo de produto e a filial de produção do pedido.',
            'Com uma filial, o Painel e o Top 100 mostram só as notas dela, contra a meta do orçamento dela (faturamento, peso e preço). As outras metas são digitadas para a empresa toda: na filial, esses indicadores ficam sem meta.',
            'Positivação, reativação e perdidos olham só as compras da filial; novo é a primeira compra na empresa. Um cliente de duas filiais conta nas duas.',
            'Justificativas, ações, metas digitadas e o fechamento são da empresa toda: na filial a tela é só leitura. A cor de cada filial é a mesma em todas as telas.'] }),
        trend: (c) => ({ title: 'Evolução dos indicadores', lines: [
            `Índice: valor do mês ÷ média mensal de ${c.prev} × 100 (só os meses com dado). 100 = um mês médio de ${c.prev}; põe R$, toneladas e clientes na mesma escala.`,
            '% da meta: real ÷ meta do mês. Mês sem meta fica sem ponto.',
            `vs ${c.prev}: real ÷ real do mesmo mês de ${c.prev} − 1.`,
            'Valor real: os números do indicador, só com indicadores da mesma unidade (um sozinho, os de clientes juntos, o faturamento com o valor do pedido ou o peso com o peso do pedido).',
            'Valor e peso do pedido: o pedido das notas do mês (sem meta). Pelo botão direito, o "Expandir dados" é o do faturamento (ou do peso), que traz o pedido ao lado.',
            'O mês em andamento fica fora das linhas (é parcial); a dica do mês mostra o parcial. Os meses fechados usam os valores do fechamento. O que fica marcado é lembrado neste navegador.'] }),
        projecao: () => ({ title: 'Projeção do mês corrente', lines: [
            'Faturado no mês até hoje + o saldo a faturar dos itens de pedido em aberto com entrega no mês. Os atrasados deste ano e os sem data de entrega entram no mês.',
            'Projeção ÷ meta de faturamento do mês: o orçamento ou, sem ele, a meta digitada. Ritmo = dias úteis passados ÷ dias úteis do mês.',
            'É a mesma base do painel Orçamento.'] }),
        pedidos_risco: () => ({ title: 'Pedidos em risco', lines: [
            'O valor da Revisão Semanal, quando digitado no "Preencher".',
            'Sem ele, os pedidos em atraso do ERP: itens de pedido em aberto com entrega antes de hoje, pelo saldo a faturar (valor e peso) e o número de pedidos.'] }),
        oportunidades: () => ({ title: 'Oportunidades abertas (ponderado)', lines: [
            'Não existe no ERP nem no ConnectMX (não há funil de oportunidades): é o valor da Revisão Semanal, digitado no "Preencher" do mês corrente.'] }),
        decisoes: () => ({ title: 'Decisões pedidas à Diretoria', lines: ['Ações do tipo "Decisão da Diretoria" com status Aberto ou Em andamento, de qualquer mês.'] }),
        vencidas: () => ({ title: 'Ações e decisões vencidas', lines: ['Status Aberto ou Em andamento e prazo antes de hoje.'] }),
        abertas: () => ({ title: 'Em aberto', lines: ['Ações e decisões com status Aberto ou Em andamento.'] }),
        concluidas: () => ({ title: 'Concluídas no ano', lines: [`Status Concluído, com a última atualização em ${(config.today ? new Date(`${config.today}T12:00:00`) : new Date()).getFullYear()}.`] }),
        comp_now: (c) => {
            const sum = ['positivacao', 'novos', 'reativacao', 'perdidos'].includes(c.indicator) ? 'A soma das linhas pode passar do total: um grupo conta em cada item onde comprou.'
                : c.indicator === 'pedidos' ? 'A soma das linhas pode passar do total: um pedido conta em cada item que teve.'
                    : ['ticket', 'preco'].includes(c.indicator) ? 'No total, a razão do mês inteiro (não a soma das linhas).'
                        : 'Cada nota cai num item só: todos os itens somam o total.';
            return { title: `${c.indicatorTab} no item`, lines: [COMPOSITION_RULE[c.indicator] || '', `A linha "Total" é o indicador do mês. ${sum}`] };
        },
        comp_before: (c) => ({ title: 'Mesmo mês do ano anterior', lines: [`A mesma conta no mesmo mês de ${c.prev}: ${(COMPOSITION_RULE[c.indicator] || '').charAt(0).toLowerCase()}${(COMPOSITION_RULE[c.indicator] || '').slice(1)}`] }),
        comp_diff: () => ({ title: 'Diferença', lines: ['Valor do mês − valor do mesmo mês do ano anterior, no item.'] }),
        comp_var: () => ({ title: 'Variação', lines: ['Valor do mês ÷ valor do mesmo mês do ano anterior − 1. Mostra "–" quando o item não teve valor no ano anterior.'] }),
        comp_share: () => ({ title: 'Participação', lines: ['Valor do item ÷ total do indicador no mês. Em faturamento e peso cada nota cai num item só, então a coluna soma 100%.'] }),
        comp_volume: (c) => ({ title: c.indicator === 'preco' ? 'Peso do item' : 'Pedidos do item', lines: [
            c.indicator === 'preco' ? 'O peso do item no mês: a base do preço médio (faturamento ÷ peso).' : 'Os pedidos do item no mês: a base do ticket médio (faturamento ÷ pedidos).'] }),
        buyer_situation: () => ({ title: 'Situação do cliente', lines: [
            'Ganho: comprou no mês e não no mesmo mês do ano anterior · Perdido: comprou no mesmo mês do ano anterior e não neste · Manteve: comprou nos dois.',
            'Ganhos − perdidos = variação da positivação.'] }),
        buyer_value: () => ({ title: 'Faturamento do cliente', lines: ['Faturamento do grupo de empresas (raiz do CNPJ ou CPF) no mês, na mesma base do painel.',
            'Mostra quanto pesa cada cliente ganho ou perdido.'] }),
        dados_acum: (c) => ({ title: `Acumulado até ${c.monthShort}`, lines: [
            'De janeiro até o mês de análise: soma (faturamento, peso, novos, reativação e pedidos), média (positivação e perdidos) ou razão das somas (ticket e preço).',
            'Nos anos anteriores, o mesmo período, para comparar igual com igual.'] }),
        dados_ticket: () => ({ title: 'Ticket médio (calculado)', lines: ['Faturamento ÷ nº de pedidos, mês a mês.', 'Meta = meta de faturamento ÷ meta de pedidos · Acumulado = Σ faturamento ÷ Σ pedidos.'] }),
        dados_preco: () => ({ title: 'Preço médio (calculado)', lines: ['Faturamento ÷ peso, mês a mês.', 'Meta = meta de faturamento ÷ meta de peso · Acumulado = Σ faturamento ÷ Σ peso.'] }),
        top_value: (c) => ({ title: `Faturamento ${c.year}`, lines: [`Faturamento do grupo de clientes (raiz do CNPJ) de janeiro até ${c.monthName} de ${c.year}, no recorte do painel.`] }),
        top_prev: (c) => ({ title: `${c.prev}`, lines: [`O mesmo período de ${c.prev}.`] }),
        top_var: () => ({ title: 'Variação', lines: ['Faturamento do período ÷ faturamento do mesmo período do ano anterior − 1.'] }),
        top_kg: () => ({ title: 'Peso', lines: ['Peso líquido faturado no período, menos a devolução.'] }),
        top_price: () => ({ title: 'R$/kg', lines: ['Faturamento ÷ peso do cliente no período.'] }),
        top_orders: () => ({ title: 'Pedidos', lines: ['Pedidos com nota no período; um pedido faturado em dois meses conta nos dois (a soma mês a mês do painel).'] }),
        top_months: () => ({ title: 'Meses com compra', lines: ['Meses do período em que o grupo teve faturamento.'] }),
        top_abc: () => ({ title: 'Curva ABC', lines: [
            'Clientes em ordem de faturamento: A = os que formam os primeiros 80% do faturamento (o que cruza os 80% também é A) · B = até 95% · C = o resto.'] }),
        top_share: () => ({ title: 'Participação', lines: ['Faturamento do cliente ÷ faturamento total do período (todos os clientes).'] }),
        top_cum: () => ({ title: 'Participação acumulada', lines: ['Soma das participações até este cliente, na ordem do ranking. É ela que define a curva ABC.'] }),
        top_count: () => ({ title: 'Clientes com compra', lines: ['Grupos de clientes (raiz do CNPJ) com faturamento no período; a curva A são os que formam 80% dele.'] }),
        top_share_tile: () => ({ title: 'Peso do Top 100', lines: ['Faturamento dos 100 maiores ÷ faturamento total do período.'] }),
        top_growth: () => ({ title: 'Total contra o ano anterior', lines: ['Faturamento total do período ÷ o do mesmo período do ano anterior − 1.'] }),
        top_lost: () => ({ title: 'Compraram no ano anterior e não neste', lines: ['Grupos com faturamento no mesmo período do ano anterior e nenhum neste; o valor é o que faturaram lá.'] }),
        goals_total: () => ({ title: 'Ano', lines: ['Soma dos meses preenchidos; em positivação e perdidos, a média dos meses (como no acumulado do painel).',
            'Nas linhas de faturamento e peso, conta também os meses do orçamento (travados). Nas da Revisão Semanal, a soma dos meses.'] }),
        erp_total: () => ({ title: 'Ano', lines: ['Soma das metas mensais do orçamento (Metas de Vendas/USU_TORCMET ou o orçamento do PBIX).'] }),
    };
    function helpButton(key, label) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'cm-help';
        button.dataset.help = key;
        // O "?" vem do CSS (::before): o texto do cabeçalho ou do card continua limpo para o "Expandir dados" e as exportações.
        button.setAttribute('aria-label', `Como é calculado: ${label || ''}`.trim());
        button.setAttribute('aria-expanded', 'false');
        return button;
    }
    const helpPop = (() => {
        let node = null;
        let owner = null;
        function close() {
            if (!node || node.hidden) return;
            node.hidden = true;
            if (owner) owner.setAttribute('aria-expanded', 'false');
            owner = null;
        }
        function open(button) {
            const entry = HELP[button.dataset.help];
            if (!entry) return;
            if (owner === button && node && !node.hidden) { close(); return; }
            close();
            if (!node) {
                node = h('div', 'cm-help-pop', null, document.body);
                node.setAttribute('role', 'dialog');
                node.hidden = true;
            }
            const spec = entry(helpContext);
            node.replaceChildren();
            h('strong', null, spec.title, node);
            spec.lines.filter(Boolean).forEach((line) => h('p', null, line, node));
            node.setAttribute('aria-label', spec.title);
            node.hidden = false;
            owner = button;
            button.setAttribute('aria-expanded', 'true');
            // Área visível sem a barra de rolagem: o balão não fica embaixo dela.
            const viewWidth = document.documentElement.clientWidth || window.innerWidth;
            const viewHeight = document.documentElement.clientHeight || window.innerHeight;
            const box = button.getBoundingClientRect();
            const left = Math.min(Math.max(box.left + box.width / 2 - node.offsetWidth / 2, 8), viewWidth - node.offsetWidth - 8);
            let top = box.bottom + 8;
            if (top + node.offsetHeight > viewHeight - 8) top = Math.max(box.top - node.offsetHeight - 8, 8);
            node.style.left = `${left}px`;
            node.style.top = `${top}px`;
        }
        // Fase de captura: o clique no "?" não chega à linha ou ao card (que abrem outras coisas).
        document.addEventListener('click', (event) => {
            const button = event.target.closest('.cm-help[data-help]');
            if (button) {
                event.preventDefault();
                event.stopPropagation();
                open(button);
                return;
            }
            if (node && !node.hidden && !node.contains(event.target)) close();
        }, true);
        document.addEventListener('keydown', (event) => { if (event.key === 'Escape') close(); });
        window.addEventListener('scroll', close, true);
        window.addEventListener('resize', close);
        return { close };
    })();

    // ------------------------------------------------------------------ gráfico da aba do indicador
    /* Como o gráfico das abas da planilha: colunas agrupadas com o real dos 3 anos (o mais antigo à esquerda)
       e a meta em linha com marcadores. Dica no mês, clique para analisar o mês e o menu do botão direito
       (MXDrill, pelo data-mx-index de cada mês). */
    const SVG_NS = 'http://www.w3.org/2000/svg';
    function svgNode(tag, attrs, parent) {
        const node = document.createElementNS(SVG_NS, tag);
        Object.entries(attrs || {}).forEach(([key, value]) => { if (value != null) node.setAttribute(key, value); });
        if (parent) parent.appendChild(node);
        return node;
    }
    // Topo do eixo em 4 passos redondos (0, 12, 24, 36, 48 em vez de 0, 12,5, 25…).
    function niceMax(value) {
        if (!value || value <= 0) return 1;
        const raw = value / 4;
        const power = 10 ** Math.floor(Math.log10(raw));
        return ([1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find((step) => step * power >= raw) || 10) * power * 4;
    }
    function comboChart(container, options) {
        container.classList.add('mx-live-chart');
        const plot = h('div', 'mx-live-plot', null, container);
        const tip = h('div', 'mx-live-tip', null, container);
        tip.hidden = true;
        let data = null;
        let progress = 1;
        let stop = () => {};
        const hideTip = () => { tip.hidden = true; };
        function showTip(lines, x, y) {
            tip.replaceChildren();
            lines.forEach((line, index) => {
                if (index) tip.appendChild(document.createElement('br'));
                const node = h(line.strong ? 'strong' : 'span', line.swatch ? 'mx-live-tip-row' : line.hint ? 'mx-live-tip-hint' : null, line.text, tip);
                if (line.swatch) {
                    const swatch = document.createElement('i');
                    swatch.style.background = `var(${line.swatch})`;
                    node.prepend(swatch);
                }
            });
            tip.hidden = false;
            tip.style.left = '0px';
            const box = container.getBoundingClientRect();
            const width = tip.offsetWidth;
            tip.style.left = `${Math.min(Math.max(x - width / 2, 4), box.width - width - 4)}px`;
            tip.style.top = `${Math.max(y - tip.offsetHeight - 12, 4)}px`;
        }
        function draw() {
            if (!data) return;
            plot.replaceChildren();
            const width = Math.max(plot.clientWidth || container.clientWidth || 640, 280);
            const narrow = width < 520;
            // Valor resumido acima de cada coluna (na vertical, para caber): todos os anos quando a coluna é larga o
            // bastante; na tela estreita, só o ano atual; sem espaço nenhum, sem rótulo.
            // Em diagonal, um rótulo encosta no vizinho quando as colunas ficam a menos de ~13 px.
            const slotGuess = (width - (narrow ? 90 : 104)) / Math.max(data.labels.length, 1);
            const barGuess = Math.min(slotGuess * 0.8, 60) / data.series.length;
            const labelMode = !options.label ? 'none' : barGuess >= 13 ? 'all' : slotGuess >= 26 ? 'current' : 'none';
            const height = (narrow ? 230 : (options.height || 290)) + (labelMode === 'none' ? 0 : 34);
            const pad = { top: labelMode === 'none' ? 14 : 46, right: labelMode === 'none' ? 10 : 40, bottom: 26, left: narrow ? 50 : 64 };
            const root = svgNode('svg', { viewBox: `0 0 ${width} ${height}`, class: 'mx-live-svg cm-combo-svg', role: 'img', 'aria-label': data.label }, plot);
            const plotW = width - pad.left - pad.right;
            const plotH = height - pad.top - pad.bottom;
            const slot = plotW / Math.max(data.labels.length, 1);
            const x = (index) => pad.left + slot * index + slot / 2;
            const values = [...data.series.flatMap((series) => series.values), ...(data.goal || []), ...(data.lines || []).flatMap((line) => line.values)].filter(finite);
            const max = niceMax(Math.max(...values, 0));
            const y = (value) => pad.top + plotH - (Math.max(value, 0) / max) * plotH;
            if (data.highlight != null) svgNode('rect', { x: x(data.highlight) - slot / 2, y: pad.top, width: slot, height: plotH, rx: 4, class: 'cm-combo-band' }, root);
            [0, 0.25, 0.5, 0.75, 1].forEach((ratio) => {
                const level = pad.top + plotH - ratio * plotH;
                svgNode('line', { x1: pad.left, x2: width - pad.right, y1: level, y2: level, class: 'mx-live-grid' }, root);
                svgNode('text', { x: pad.left - 6, y: level + 3, 'text-anchor': 'end', class: 'mx-live-axis' }, root).textContent = options.axis(max * ratio);
            });
            data.labels.forEach((label, index) => {
                svgNode('text', { x: x(index), y: height - 8, 'text-anchor': 'middle', class: `mx-live-axis${index === data.highlight ? ' cm-axis-on' : ''}` }, root).textContent = label;
            });
            const group = Math.min(slot * 0.8, 60);
            const bar = group / data.series.length;
            data.series.forEach((series, position) => series.values.forEach((value, index) => {
                if (!finite(value) || value <= 0) return;
                const top = y(value * progress);
                svgNode('rect', {
                    x: x(index) - group / 2 + bar * position + 0.6, y: top, width: Math.max(bar - 1.2, 1), height: Math.max(y(0) - top, 1), rx: 2,
                    class: `cm-bar ${series.className}`,
                }, root);
            }));
            if (data.goal && data.goal.some(finite)) {
                let path = '';
                let open = false;
                data.goal.forEach((value, index) => {
                    if (!finite(value)) { open = false; return; }
                    path += `${open ? 'L' : 'M'}${x(index).toFixed(1)} ${y(value).toFixed(1)} `;
                    open = true;
                });
                svgNode('path', { d: path.trim(), class: 'cm-goal-line', opacity: progress }, root);
                data.goal.forEach((value, index) => {
                    if (finite(value)) svgNode('circle', { cx: x(index), cy: y(value), r: narrow ? 3 : 3.6, class: 'cm-goal-dot', opacity: progress }, root);
                });
            }
            // Outras linhas (o pedido ao lado do faturado): tracejadas, com marcador em losango vazado.
            (data.lines || []).forEach((line) => {
                let path = '';
                let open = false;
                line.values.forEach((value, index) => {
                    if (!finite(value)) { open = false; return; }
                    path += `${open ? 'L' : 'M'}${x(index).toFixed(1)} ${y(value).toFixed(1)} `;
                    open = true;
                });
                if (path) svgNode('path', { d: path.trim(), class: `${line.className}-line`, opacity: progress }, root);
                const size = narrow ? 3.2 : 3.8;
                line.values.forEach((value, index) => {
                    if (!finite(value)) return;
                    const cx = x(index);
                    const cy = y(value);
                    svgNode('rect', {
                        x: (cx - size).toFixed(1), y: (cy - size).toFixed(1), width: (size * 2).toFixed(1), height: (size * 2).toFixed(1),
                        transform: `rotate(45 ${cx.toFixed(1)} ${cy.toFixed(1)})`, class: `${line.className}-dot`, opacity: progress,
                    }, root);
                });
            });
            if (labelMode !== 'none' && progress >= 1) {
                const last = data.series.length - 1;
                // Da direita para a esquerda no mês: o rótulo sobe até a coluna mais alta à sua direita, para a diagonal
                // não atravessar a vizinha; os do mesmo mês ficam paralelos, um ao lado do outro.
                // O losango do pedido fica no centro do mês: os rótulos da coluna do centro e das da esquerda começam acima dele.
                const markerSize = (narrow ? 3.2 : 3.8) * 1.5 + 1;
                data.labels.forEach((_month, index) => {
                    let ceiling = Infinity;
                    const markers = (data.lines || []).map((line) => line.values[index]).filter(finite).map((value) => y(value) - markerSize);
                    const markerTop = markers.length ? Math.min(...markers) : Infinity;
                    for (let position = last; position >= 0; position -= 1) {
                        const value = data.series[position].values[index];
                        if (!finite(value) || value <= 0) continue;
                        const top = y(value);
                        const cx = x(index) - group / 2 + bar * position + bar / 2;
                        const start = Math.min(top, ceiling, cx <= x(index) + 1 ? markerTop : Infinity);
                        ceiling = start;
                        if (labelMode === 'current' && position !== last) continue;
                        const ty = start - 3;
                        svgNode('text', {
                            x: cx.toFixed(1), y: ty.toFixed(1), transform: `rotate(-45 ${cx.toFixed(1)} ${ty.toFixed(1)})`, 'text-anchor': 'start', 'dominant-baseline': 'central',
                            class: `cm-bar-label${position === last ? ' is-current' : ''}`,
                        }, root).textContent = options.label(value);
                    }
                });
            }
            data.labels.forEach((label, index) => {
                const hit = svgNode('rect', {
                    x: x(index) - slot / 2, y: pad.top, width: slot, height: plotH, fill: 'transparent', class: 'mx-live-hit', tabindex: 0,
                    'data-mx-index': index, 'aria-label': options.describe(index),
                }, root);
                const show = () => {
                    const box = root.getBoundingClientRect();
                    const scale = box.width / width;
                    showTip(options.tip(index), x(index) * scale, (pad.top + 36) * scale);
                };
                hit.addEventListener('pointerenter', show);
                hit.addEventListener('focus', show);
                hit.addEventListener('pointerleave', hideTip);
                hit.addEventListener('blur', hideTip);
                if (options.onSelect) {
                    hit.style.cursor = 'pointer';
                    hit.addEventListener('click', () => options.onSelect(index));
                    hit.addEventListener('keydown', (event) => { if (event.key === 'Enter') options.onSelect(index); });
                }
            });
        }
        D.attach(container, {
            name: options.name || '',
            label: (index) => (data ? data.labels[index] : ''),
            table: () => options.table(),
            drill: (index) => options.drill(index),
            canDrill: (index) => !!data && options.canDrill(index),
        });
        if (window.ResizeObserver) {
            let last = container.clientWidth;
            new ResizeObserver(() => {
                if (data && Math.abs(container.clientWidth - last) > 8) { last = container.clientWidth; draw(); }
            }).observe(container);
        }
        return {
            update(next) {
                data = next;
                hideTip();  // a dica aberta era do indicador anterior
                stop();
                stop = L.tween(0, 1, L.reduceMotion ? 0 : 520, (value) => { progress = value; draw(); });
            },
        };
    }

    // ------------------------------------------------------------------ preencher dados manualmente
    /* O que não sai de consulta (metas sem fonte e os números da Revisão Semanal) se digita numa janela no padrão
       do "Expandir dados". Grava em "Metas e dados" e recarrega a tela, porque status, acumulado e abas são
       recalculados no servidor; o aviso de "salvo" aparece depois da recarga. */
    const FLASH_KEY = 'cm-flash';
    // Valor do campo sem separador de milhar ("1234,5"): é o que o servidor lê sem ambiguidade.
    const plainNumber = (value) => (finite(value) ? String(Math.round(value * 10000) / 10000).replace('.', ',') : '');
    // Como committee.parse_number: "1.234,5", "1234.5", "1.234" (milhar), "12%"; vazio é null; inválido é NaN.
    function parseTyped(text) {
        const raw = String(text == null ? '' : text).trim().replace(/\s/g, '').replace(/%$/, '');
        if (raw === '') return null;
        let normal = raw;
        if (raw.includes(',')) normal = raw.replace(/\./g, '').replace(',', '.');
        else if (/^-?\d{1,3}(\.\d{3})+$/.test(raw)) normal = raw.replace(/\./g, '');
        const value = Number(normal);
        return Number.isFinite(value) ? value : NaN;
    }
    const PENCIL = 'M4 20h4L18.5 9.5l-4-4L4 16v4zM13 7l4 4';
    function pencil(parent) {
        const icon = svgNode('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true', class: 'cm-pencil' }, parent);
        svgNode('path', { d: PENCIL }, icon);
        return icon;
    }
    // Botão "Preencher" (ou "Editar"): visível onde falta o dado; o clique não chega à linha ou ao card.
    function fillButton(parent, text, handler, options = {}) {
        const button = h('button', `cm-fill-btn${options.quiet ? ' is-quiet' : ''}${options.className ? ` ${options.className}` : ''}`, null, parent);
        button.type = 'button';
        pencil(button);
        if (!options.quiet) h('span', null, text, button);
        button.title = options.title || text;
        button.setAttribute('aria-label', options.title || text);
        button.addEventListener('click', (event) => { event.preventDefault(); event.stopPropagation(); handler(); });
        return button;
    }
    function flashLater(text) {
        try { window.sessionStorage.setItem(FLASH_KEY, text); } catch (error) { /* sem armazenamento: só não mostra o aviso */ }
    }
    function showFlash(anchor) {
        let text = null;
        try { text = window.sessionStorage.getItem(FLASH_KEY); window.sessionStorage.removeItem(FLASH_KEY); } catch (error) { text = null; }
        if (!text || !anchor) return;
        const alert = document.createElement('div');
        alert.className = 'mx-alert is-good cm-flash';
        alert.setAttribute('role', 'status');
        const icon = svgNode('svg', { class: 'mx-ico', 'aria-hidden': 'true' }, alert);
        svgNode('use', { href: '#mx-i-info' }, icon);
        h('div', null, text, alert);
        anchor.parentNode.insertBefore(alert, anchor);
        window.setTimeout(() => alert.remove(), 8000);
    }
    const fillDialog = (() => {
        let dialog = null;
        let parts = null;
        let spec = null;
        let returnFocus = null;
        const editable = () => [...parts.grid.querySelectorAll('input:not([disabled])')];
        function refreshTotal() {
            if (spec.months.length < 2) { parts.total.textContent = ''; return; }
            const values = [...parts.grid.querySelectorAll('input')]
                .map((input) => (input.disabled ? Number(input.dataset.value) : parseTyped(input.value))).filter((value) => finite(value));
            if (!values.length) { parts.total.textContent = 'Nenhum mês preenchido.'; return; }
            const sum = values.reduce((acc, value) => acc + value, 0);
            parts.total.textContent = `${spec.average ? 'Média dos meses' : 'Total do ano'}: ${show(spec.unit, spec.average ? sum / values.length : sum, true)} · ${values.length} de 12 meses com meta`;
        }
        function build() {
            dialog = h('dialog', 'mx-drill cm-fill', null, document.body);
            dialog.setAttribute('aria-labelledby', 'cmFillTitle');
            const form = h('form', 'mx-drill-panel cm-fill-panel', null, dialog);
            form.noValidate = true;
            const head = h('header', 'mx-drill-head', null, form);
            const heading = h('div', 'mx-drill-heading', null, head);
            h('span', 'mx-kicker', 'Preencher dados manualmente', heading);
            const title = h('h2', 'mx-drill-title', null, heading);
            title.id = 'cmFillTitle';
            const sub = h('p', 'mx-drill-sub', null, heading);
            const close = h('button', 'mx-icon-btn', null, head);
            close.type = 'button';
            close.title = 'Fechar (Esc)';
            close.setAttribute('aria-label', 'Fechar');
            svgNode('use', { href: '#mx-i-close' }, svgNode('svg', { class: 'mx-ico', 'aria-hidden': 'true' }, close));
            const body = h('div', 'cm-fill-body', null, form);
            const unit = h('p', 'cm-fill-unit', null, body);
            const grid = h('div', 'cm-fill-grid', null, body);
            const total = h('p', 'cm-fill-total', null, body);
            const noteField = h('label', 'cm-field', null, body);
            const noteLabel = h('span', null, null, noteField);
            const note = h('input', 'mx-input', null, noteField);
            note.maxLength = 200;
            note.autocomplete = 'off';
            h('p', 'cm-fill-hint', 'Digite como no Excel (1.234,5 ou 1234,5). Colar uma linha copiada do Excel preenche os meses seguidos. Campo vazio apaga o mês. Fica gravado no ConnectMX (o ERP não é tocado).', body);
            const foot = h('footer', 'cm-fill-foot', null, form);
            const status = h('span', 'cm-status-text', null, foot);
            status.setAttribute('role', 'status');
            status.setAttribute('aria-live', 'polite');
            const cancel = h('button', 'mx-btn mx-btn-ghost', 'Cancelar', foot);
            cancel.type = 'button';
            const save = h('button', 'mx-btn', 'Salvar', foot);
            save.type = 'submit';
            parts = { title, sub, unit, grid, total, note, noteLabel, status, save };
            const shut = () => dialog.close();
            close.addEventListener('click', shut);
            cancel.addEventListener('click', shut);
            dialog.addEventListener('click', (event) => { if (event.target === dialog) shut(); });
            dialog.addEventListener('close', () => {
                document.documentElement.classList.remove('mx-drill-open');
                if (returnFocus && returnFocus.isConnected) returnFocus.focus({ preventScroll: true });
            });
            form.addEventListener('submit', submit);
        }
        function open(next) {
            if (!dialog) build();
            spec = next;
            returnFocus = document.activeElement;
            parts.title.textContent = spec.title;
            parts.sub.textContent = spec.sub || '';
            parts.unit.textContent = spec.unitHint || '';
            parts.unit.hidden = !spec.unitHint;
            parts.noteLabel.textContent = spec.noteLabel || 'Observação: de onde vem o número';
            parts.note.placeholder = spec.notePlaceholder || 'Ex.: definido no pré-comitê de 08/12';
            parts.note.value = spec.note || '';
            parts.grid.replaceChildren();
            parts.grid.classList.toggle('is-single', spec.months.length === 1);
            const cells = spec.months.map((item) => {
                const field = h('label', `cm-fill-cell${item.locked ? ' is-locked' : ''}${item.month === spec.focus && spec.months.length > 1 ? ' is-focus' : ''}`, null, parts.grid);
                h('span', null, item.label, field);
                const input = h('input', 'mx-input', null, field);
                input.inputMode = 'decimal';
                input.autocomplete = 'off';
                input.dataset.month = item.month;
                if (item.locked) {
                    input.disabled = true;
                    input.value = show(spec.unit, item.lockedValue, true);
                    input.dataset.value = item.lockedValue;
                    input.title = item.lockedText || 'Vem de consulta: não se digita';
                } else {
                    input.value = plainNumber(item.value);
                    if (item.title) input.title = item.title;
                }
                input.addEventListener('input', () => { input.classList.add('is-dirty'); refreshTotal(); });
                return input;
            });
            const open = cells.filter((input) => !input.disabled);
            open.forEach((input, index) => {
                // Colar do Excel: valores separados por tabulação ou linha preenchem os meses seguintes.
                input.addEventListener('paste', (event) => {
                    const text = (event.clipboardData || window.clipboardData).getData('text');
                    const values = text.split(/\t|\r?\n/).filter((part) => part !== '');
                    if (values.length < 2) return;
                    event.preventDefault();
                    values.slice(0, open.length - index).forEach((value, offset) => { open[index + offset].value = value.trim(); open[index + offset].classList.add('is-dirty'); });
                    refreshTotal();
                });
                input.addEventListener('keydown', (event) => {
                    if (event.key !== 'Enter' || !open[index + 1]) return;
                    event.preventDefault();
                    open[index + 1].focus();
                    open[index + 1].select();
                });
            });
            refreshTotal();
            setStatus(parts.status, open.length ? '' : 'Nada a preencher: todos os meses vêm de consulta.');
            parts.save.disabled = !open.length;
            document.documentElement.classList.add('mx-drill-open');
            dialog.showModal();
            const target = open.find((input) => Number(input.dataset.month) === spec.focus) || open.find((input) => !input.value) || open[0] || parts.note;
            target.focus();
            if (target.select) target.select();
        }
        async function submit(event) {
            event.preventDefault();
            const values = {};
            const wrong = editable().find((input) => Number.isNaN(parseTyped(input.value)) || parseTyped(input.value) < 0);
            if (wrong) {
                setStatus(parts.status, `Valor inválido em ${wrong.previousElementSibling.textContent}: use só números (sem negativos).`, 'bad');
                wrong.focus();
                return;
            }
            editable().forEach((input) => { values[input.dataset.month] = input.value.trim(); });
            parts.save.disabled = true;
            setStatus(parts.status, 'Salvando…');
            try {
                const result = await postJSON(spec.url, spec.payload(values, parts.note.value.trim()));
                if (!result.changed) {
                    setStatus(parts.status, 'Nada mudou.');
                    parts.save.disabled = false;
                    return;
                }
                flashLater(spec.done(result.changed));
                window.location.reload();
            } catch (error) {
                setStatus(parts.status, error.message, 'bad');
                parts.save.disabled = false;
            }
        }
        return { open };
    })();

    // ------------------------------------------------------------------ ação junto da justificativa
    /* Campos da ação (plano ou decisão) na mesma tela da justificativa, no indicador e em cada agrupamento: a ação
       entra em "Ações e decisões" com número automático, e a que já está ligada aparece para editar. */
    function planFields(container, choices) {
        container.replaceChildren();
        container.classList.add('cm-plan');
        const head = h('div', 'cm-plan-head', null, container);
        const toggleWrap = h('label', 'cm-plan-toggle', null, head);
        const toggle = h('input', null, null, toggleWrap);
        toggle.type = 'checkbox';
        const toggleText = h('span', null, 'Registrar uma ação (plano ou decisão)', toggleWrap);
        const badgeNode = h('span', 'cm-plan-badge', null, head);
        const grid = h('div', 'cm-plan-grid', null, container);
        const field = (label, node, wide) => {
            const wrap = h('label', `cm-field${wide ? ' cm-wide' : ''}`, null, grid);
            h('span', null, label, wrap);
            wrap.appendChild(node);
            return node;
        };
        const select = (items) => {
            const node = document.createElement('select');
            node.className = 'mx-select';
            (items || []).forEach((item) => { const option = h('option', null, item.label, node); option.value = item.value; });
            return node;
        };
        const textarea = () => Object.assign(document.createElement('textarea'), { className: 'mx-input', rows: 2, maxLength: 4000 });
        const kind = field('Tipo', select(choices.kinds));
        const board = field('Diretoria', select(choices.boards));
        const status = field('Status', select(choices.statuses));
        const what = field('O que fazer ou o que decidir (comece com verbo)', textarea(), true);
        const who = field('Responsável (quem executa)', Object.assign(document.createElement('input'), { className: 'mx-input', maxLength: 120 }));
        const deadline = field('Prazo', Object.assign(document.createElement('input'), { className: 'mx-input', type: 'date' }));
        const result = field('Resultado ou decisão tomada (ao concluir)', textarea(), true);
        let linked = null;
        let readOnly = false;
        const sync = () => { grid.hidden = !toggle.checked; };
        toggle.addEventListener('change', () => { sync(); if (toggle.checked) what.focus(); });
        const inDays = (days) => {
            const day = new Date(`${choices.today || new Date().toISOString().slice(0, 10)}T12:00:00`);
            day.setDate(day.getDate() + days);
            return day.toISOString().slice(0, 10);
        };
        return {
            fill(action) {
                linked = action || null;
                toggle.checked = !!linked;
                toggle.disabled = !!linked;
                toggleText.textContent = linked ? `Ação nº ${linked.number} (em Ações e decisões)` : 'Registrar uma ação (plano ou decisão)';
                badgeNode.replaceChildren();
                if (linked) {
                    const tone = linked.overdue ? 'bad' : linked.status === 'concluido' ? 'good' : linked.status === 'cancelado' ? 'muted' : 'info';
                    badge(tone, `${linked.status_label}${linked.overdue ? ' · prazo vencido' : ''}`, badgeNode);
                }
                kind.value = linked ? linked.kind : 'plano';
                board.value = linked ? linked.board_key : 'comercial';
                status.value = linked ? linked.status : 'aberto';
                what.value = linked ? linked.description : '';
                who.value = linked ? linked.responsible : '';
                deadline.value = linked ? linked.deadline : inDays(30);
                result.value = linked ? (linked.result || '') : '';
                if (readOnly) {
                    // Mês fechado: a ação aparece, mas se atualiza em Ações e decisões.
                    toggle.disabled = true;
                    if (!linked) toggleText.textContent = 'Nenhuma ação registrada no mês';
                    grid.querySelectorAll('input, select, textarea').forEach((node) => { node.disabled = true; });
                }
                sync();
            },
            lock() { readOnly = true; },
            read() {
                if (!toggle.checked) return null;
                const plan = {
                    tipo: kind.value, diretoria: board.value, status: status.value, descricao: what.value.trim(),
                    responsavel: who.value.trim(), prazo: deadline.value, resultado: result.value.trim(),
                };
                // A ação que já existe guarda o assunto, a data do comitê e a origem que tinha.
                if (linked) Object.assign(plan, { assunto: linked.subject, data_comite: linked.committee_date, origem: linked.origin });
                return plan;
            },
            check(plan) {
                if (!plan) return '';
                if (!plan.descricao) { what.focus(); return 'Ação: escreva o que fazer ou o que decidir.'; }
                if (!plan.responsavel) { who.focus(); return 'Ação: informe o responsável.'; }
                if (!plan.prazo) { deadline.focus(); return 'Ação: informe o prazo.'; }
                if (plan.status === 'concluido' && !plan.resultado) { result.focus(); return 'Ação: ao concluir, escreva o resultado.'; }
                return '';
            },
        };
    }
    // Janela da justificativa e da ação de um agrupamento ("O que explica o mês"): família, representante, unidade ou cliente.
    const noteDialog = (() => {
        let dialog = null;
        let parts = null;
        let spec = null;
        let plan = null;
        let returnFocus = null;
        function build(choices) {
            dialog = h('dialog', 'mx-drill cm-fill cm-note-dialog', null, document.body);
            dialog.setAttribute('aria-labelledby', 'cmNoteDialogTitle');
            const form = h('form', 'mx-drill-panel cm-fill-panel', null, dialog);
            form.noValidate = true;
            const head = h('header', 'mx-drill-head', null, form);
            const heading = h('div', 'mx-drill-heading', null, head);
            h('span', 'mx-kicker', 'Justificativa e ação', heading);
            const title = h('h2', 'mx-drill-title', null, heading);
            title.id = 'cmNoteDialogTitle';
            const sub = h('p', 'mx-drill-sub', null, heading);
            const close = h('button', 'mx-icon-btn', null, head);
            close.type = 'button';
            close.title = 'Fechar (Esc)';
            close.setAttribute('aria-label', 'Fechar');
            svgNode('use', { href: '#mx-i-close' }, svgNode('svg', { class: 'mx-ico', 'aria-hidden': 'true' }, close));
            const body = h('div', 'cm-fill-body', null, form);
            const label = h('label', 'cm-field', null, body);
            h('span', null, 'Justificativa (fato e número)', label);
            const text = h('textarea', 'mx-input', null, label);
            text.rows = 4;
            text.maxLength = 4000;
            plan = planFields(h('div', null, null, body), choices);
            const foot = h('footer', 'cm-fill-foot', null, form);
            const status = h('span', 'cm-status-text', null, foot);
            status.setAttribute('role', 'status');
            status.setAttribute('aria-live', 'polite');
            const cancel = h('button', 'mx-btn mx-btn-ghost', 'Cancelar', foot);
            cancel.type = 'button';
            const save = h('button', 'mx-btn', 'Salvar justificativa e ação', foot);
            save.type = 'submit';
            parts = { title, sub, text, status, save };
            const shut = () => dialog.close();
            close.addEventListener('click', shut);
            cancel.addEventListener('click', shut);
            dialog.addEventListener('click', (event) => { if (event.target === dialog) shut(); });
            dialog.addEventListener('close', () => {
                document.documentElement.classList.remove('mx-drill-open');
                if (returnFocus && returnFocus.isConnected) returnFocus.focus({ preventScroll: true });
            });
            form.addEventListener('submit', async (event) => {
                event.preventDefault();
                const planned = plan.read();
                const problem = plan.check(planned);
                if (problem) { setStatus(parts.status, problem, 'bad'); return; }
                if (!parts.text.value.trim() && !planned && !spec.text) {
                    setStatus(parts.status, 'Escreva a justificativa ou registre uma ação.', 'bad');
                    parts.text.focus();
                    return;
                }
                parts.save.disabled = true;
                setStatus(parts.status, 'Salvando…');
                try {
                    const result = await postJSON(spec.url, { ...spec.payload, texto: parts.text.value, ...(planned ? { plano: planned } : {}) });
                    spec.saved(result);
                    dialog.close();
                } catch (error) {
                    setStatus(parts.status, error.message, 'bad');
                } finally {
                    parts.save.disabled = false;
                }
            });
        }
        return {
            open(next) {
                if (!dialog) build(next.choices);
                spec = next;
                returnFocus = document.activeElement;
                parts.title.textContent = spec.title;
                parts.sub.textContent = spec.sub || '';
                parts.text.value = spec.text || '';
                parts.text.placeholder = spec.placeholder || '';
                plan.fill(spec.action);
                setStatus(parts.status, spec.by ? `Última edição: ${spec.by}, ${spec.at}` : '');
                document.documentElement.classList.add('mx-drill-open');
                dialog.showModal();
                parts.text.focus();
            },
        };
    })();

    // ------------------------------------------------------------------ Fechar o mês (Painel e Ata)
    /* Botão "Fechar o mês": confirmação com o que trava e um "Sim" que só libera depois da contagem, para
       ninguém fechar sem querer. Fechado, nada do mês muda mais (permanente; o servidor recusa qualquer
       gravação). */
    function lockIcon(parent, className = 'cm-lock') {
        const svg = svgNode('svg', { class: className, viewBox: '0 0 24 24', 'aria-hidden': 'true' }, parent);
        svgNode('rect', { x: 5, y: 11, width: 14, height: 10, rx: 2 }, svg);
        svgNode('path', { d: 'M8 11V8a4 4 0 0 1 8 0v3' }, svg);
        return svg;
    }
    const closedLabel = (closed) => (closed ? `Mês fechado em ${closed.at}${closed.by ? ` por ${closed.by}` : ''}` : '');
    const CLOSE_SECONDS = 5;
    const closeDialog = (() => {
        let dialog = null;
        let parts = null;
        let spec = null;
        let timer = null;
        let returnFocus = null;
        const stop = () => { if (timer) { window.clearInterval(timer); timer = null; } };
        // O "Sim" só libera depois de CLOSE_SECONDS segundos, a cada vez que a janela abre.
        function countdown() {
            stop();
            let left = CLOSE_SECONDS;
            parts.yes.disabled = true;
            const paint = () => { parts.yes.textContent = left > 0 ? `Sim, fechar o mês (${left})` : 'Sim, fechar o mês'; };
            paint();
            timer = window.setInterval(() => {
                left -= 1;
                paint();
                if (left <= 0) {
                    stop();
                    parts.yes.disabled = false;
                }
            }, 1000);
        }
        function build() {
            dialog = h('dialog', 'mx-drill cm-fill cm-close-dialog', null, document.body);
            dialog.setAttribute('aria-labelledby', 'cmCloseTitle');
            dialog.setAttribute('aria-describedby', 'cmCloseWarn');
            const panel = h('div', 'mx-drill-panel cm-fill-panel', null, dialog);
            const head = h('header', 'mx-drill-head', null, panel);
            const heading = h('div', 'mx-drill-heading', null, head);
            h('span', 'mx-kicker', 'Fechar o mês', heading);
            const title = h('h2', 'mx-drill-title', null, heading);
            title.id = 'cmCloseTitle';
            const sub = h('p', 'mx-drill-sub', null, heading);
            const close = h('button', 'mx-icon-btn', null, head);
            close.type = 'button';
            close.title = 'Fechar (Esc)';
            close.setAttribute('aria-label', 'Fechar');
            svgNode('use', { href: '#mx-i-close' }, svgNode('svg', { class: 'mx-ico', 'aria-hidden': 'true' }, close));
            const body = h('div', 'cm-fill-body cm-close-body', null, panel);
            const warn = h('p', 'cm-close-warn', null, body);
            warn.id = 'cmCloseWarn';
            lockIcon(warn);
            h('span', null, 'Depois de fechado, o mês não aceita mais alterações, e não há como reabrir pela tela:', warn);
            const list = h('ul', 'cm-close-list', null, body);
            [
                'as justificativas do mês (dos indicadores e de cada agrupamento) e as observações da ata ficam travadas;',
                'as metas e os números digitados do mês não mudam mais;',
                'o real, a meta e o status dos 9 indicadores ficam os de agora, mesmo que o ERP ou o orçamento mudem depois;',
                'as ações continuam em Ações e decisões, onde o status e o resultado seguem sendo atualizados.',
            ].forEach((text) => h('li', null, text, list));
            const summary = h('p', 'cm-close-summary', null, body);
            const blocked = h('div', 'mx-alert is-bad cm-close-blocked', null, body);
            blocked.setAttribute('role', 'alert');
            const foot = h('footer', 'cm-fill-foot', null, panel);
            const status = h('span', 'cm-status-text', null, foot);
            status.setAttribute('role', 'status');
            status.setAttribute('aria-live', 'polite');
            const cancel = h('button', 'mx-btn mx-btn-ghost', 'Cancelar', foot);
            cancel.type = 'button';
            const yes = h('button', 'mx-btn cm-close-yes', 'Sim, fechar o mês', foot);
            yes.type = 'button';
            parts = { title, sub, summary, blocked, status, cancel, yes };
            const shut = () => dialog.close();
            close.addEventListener('click', shut);
            cancel.addEventListener('click', shut);
            dialog.addEventListener('click', (event) => { if (event.target === dialog && !cancel.disabled) shut(); });
            dialog.addEventListener('cancel', (event) => { if (cancel.disabled) event.preventDefault(); });
            dialog.addEventListener('close', () => {
                stop();
                document.documentElement.classList.remove('mx-drill-open');
                if (returnFocus && returnFocus.isConnected) returnFocus.focus({ preventScroll: true });
            });
            yes.addEventListener('click', async () => {
                if (yes.disabled || timer || !spec || !spec.can_close) return;
                yes.disabled = true;
                cancel.disabled = true;
                close.disabled = true;
                setStatus(status, 'Fechando o mês…');
                try {
                    const result = await postJSON(spec.url, { ano: spec.year, mes: spec.month, confirmado: true });
                    setStatus(status, `${closedLabel(result.closed)}. Atualizando a tela…`, 'good');
                    window.setTimeout(() => window.location.reload(), 800);
                } catch (error) {
                    setStatus(status, error.message, 'bad');
                    yes.disabled = false;
                    cancel.disabled = false;
                    close.disabled = false;
                }
            });
        }
        return {
            open(next) {
                if (!dialog) build();
                spec = next;
                returnFocus = document.activeElement;
                parts.title.textContent = `Fechar ${spec.label}?`;
                const counts = spec.counts || {};
                parts.sub.textContent = `${counts.no_alvo || 0} no alvo · ${counts.atencao || 0} em atenção · ${counts.abaixo || 0} abaixo · ${counts.sem_meta || 0} sem meta`;
                parts.summary.textContent = spec.data_at ? `A foto do fechamento usa os dados do ERP consultados às ${spec.data_at}.` : '';
                parts.blocked.replaceChildren();
                parts.blocked.hidden = !!spec.can_close;
                if (!spec.can_close) {
                    h('strong', null, 'Ainda não dá para fechar. ', parts.blocked);
                    parts.blocked.appendChild(document.createTextNode(spec.reason || ''));
                    if ((spec.missing || []).length) {
                        const missing = h('ul', 'cm-close-list', null, parts.blocked);
                        spec.missing.forEach((item) => h('li', null, `${item.tab}: ${item.status_label}`, missing));
                    }
                }
                setStatus(parts.status, '');
                parts.cancel.disabled = false;
                document.documentElement.classList.add('mx-drill-open');
                dialog.showModal();
                // O foco começa no "Cancelar": Enter ou espaço sem querer não fecham o mês.
                parts.cancel.focus();
                if (spec.can_close) countdown();
                else {
                    stop();
                    parts.yes.disabled = true;
                    parts.yes.textContent = 'Sim, fechar o mês';
                }
            },
        };
    })();
    function initClose() {
        const button = byId('cmCloseMonth');
        if (!button || !config.close) return;
        button.addEventListener('click', () => closeDialog.open(config.close));
    }

    // ------------------------------------------------------------------ Painel (mini abas da planilha)
    function initPanel() {
        const data = read('cmData');
        if (!data) return;
        const { year, month } = data;
        const rows = data.rows;
        const byKey = Object.fromEntries(rows.map((row) => [row.key, row]));
        const keys = rows.map((row) => row.key);
        const monthTag = `${SHORT[month - 1]}/${String(year).slice(2)}`;
        // Filtro de filial (?filial=): os números, o "Expandir dados" e os links da tela ficam na filial.
        const branch = config.branch || null;
        const branchQuery = branch ? `&filial=${branch.code}` : '';
        const detailUrl = (key, accumulated, targetYear = year, targetMonth = month) => `${config.detail_url}?indicador=${encodeURIComponent(key)}&ano=${targetYear}&mes=${targetMonth}${accumulated ? '&acumulado=1' : ''}${branchQuery}`;
        const good = (row, change) => (finite(change) ? ((row.dir === 'down' ? change <= 0 : change >= 0) ? 'good' : 'bad') : null);
        const toneClass = (row, change) => (good(row, change) ? `cm-${good(row, change)}` : '');
        const tolerance = finite(data.tolerance) ? `${N1.format(data.tolerance * 100).replace(',0', '')}%` : '–';
        helpContext.tolerance = tolerance;
        const VALUE_TYPE = { money: 'money', kg: 'kg', int: 'dec', price: 'dec' };
        const signed = (unit, value) => (finite(value) ? `${value > 0 ? '+' : ''}${show(unit, value)}` : '–');
        // O pedido das notas (faturamento e peso): o faturado contra ele e o acumulado de uma série dele.
        const vsOrder = (real, ordered) => (finite(real) && ordered ? real / ordered - 1 : null);
        function orderAcc(row, series, upto) {
            const values = ((row.order && row.order.series[series]) || []).slice(0, upto);
            if (!values.length || values.some((value) => !finite(value))) return null;
            return values.reduce((acc, value) => acc + value, 0);
        }
        const orderTitle = (row, value, real) => `${ORDER_LABEL[row.key]}: ${show(row.unit, value, true)}\nFaturado × pedido: ${signedPct(vsOrder(real, value))}`;

        // ---- o que não sai de consulta: botão "Preencher" (metas sem fonte e números da Revisão Semanal)
        const manual = data.manual || { goals: {}, weekly: {} };
        // Metas e dados digitados só para quem tem "Editar metas e dados do comitê" no cadastro (ou é administrador).
        const canEdit = !!config.can_edit;
        // Mês fechado ("Fechar o mês"): nada do mês muda mais; os meses fechados do ano ficam travados nos "Preencher".
        const closedInfo = data.closed || null;
        const monthClosed = !!closedInfo;
        // Justificativas e ações: só leitura no mês fechado; na visão de uma filial não aparecem (são do total da empresa).
        const notesOff = monthClosed || !!branch;
        const closedMonths = new Set(data.closed_months || []);
        const AVERAGE = new Set(['positivacao', 'perdidos']);
        const UNIT_HINT = { money: 'Valores em R$.', kg: 'Valores em kg (o painel mostra em toneladas).', int: 'Quantidades inteiras.', price: 'Valores em R$/kg.' };
        const locked = (key, index) => !!(manual.goals[key] && manual.goals[key].locked[index]) || closedMonths.has(index + 1);
        const missingGoal = (key) => !!byKey[key] && SHORT.some((_, index) => !finite(byKey[key].series.goal[index]) && !locked(key, index));
        // Onde se digita a meta de um indicador: a dele; o ticket sai da meta de pedidos e o preço, das de faturamento e peso.
        function goalTarget(row) {
            if (!canEdit) return null;
            if (row.key === 'ticket') return 'pedidos';
            if (row.key === 'preco') return ['faturamento', 'peso'].find(missingGoal) || null;
            const entry = manual.goals[row.key];
            return entry && entry.locked.some((item, index) => !item && !closedMonths.has(index + 1)) ? row.key : null;
        }
        const lastNote = (entry) => [...(entry.notes || [])].reverse().find(Boolean) || '';
        const typedBy = (entry, index) => (entry.by && entry.by[index] ? `Digitado por ${entry.by[index]} em ${entry.at[index]}` : '');
        function openGoal(key, focus) {
            if (!canEdit) return;
            const entry = manual.goals[key];
            const info = byKey[key];
            if (!entry || !info) return;
            fillDialog.open({
                title: `Meta de ${info.tab.toLowerCase()} · ${year}`,
                sub: entry.budget ? 'Só nos meses sem meta no orçamento (Metas de Vendas): os meses com meta do orçamento ficam travados.'
                    : `Não existe meta de ${info.tab.toLowerCase()} no ERP. ${AVERAGE.has(key) ? 'A meta do acumulado é a média dos meses.' : 'A meta do acumulado é a soma dos meses.'}`,
                unitHint: UNIT_HINT[info.unit] || '', unit: info.unit, average: AVERAGE.has(key), focus: focus || month,
                months: SHORT.map((label, index) => {
                    const closedMonth = closedMonths.has(index + 1);
                    return {
                        label, month: index + 1, value: entry.values[index], locked: entry.locked[index] || closedMonth,
                        lockedValue: closedMonth ? info.series.goal[index] : entry.budget ? entry.budget[index] : null,
                        lockedText: closedMonth ? 'Mês fechado: não muda mais' : 'Meta do orçamento: altere em Metas de Vendas', title: typedBy(entry, index),
                    };
                }),
                note: lastNote(entry), url: config.save_url,
                payload: (values, note) => ({ ano: year, metas: { [key]: values }, notas: { [key]: note } }),
                done: (changed) => `Meta de ${info.tab.toLowerCase()} de ${year} salva (${changed} ${changed === 1 ? 'mês alterado' : 'meses alterados'}).`,
            });
        }
        function openWeekly(name) {
            if (!canEdit) return;
            const entry = manual.weekly[name];
            const current = data.current;
            if (!entry || !current) return;
            const index = current.month - 1;
            fillDialog.open({
                title: `${entry.label} · ${current.month_label}`,
                sub: name === 'oportunidades' ? 'Valor ponderado das oportunidades em aberto, levantado na Revisão Semanal. Não existe no ERP nem no ConnectMX.'
                    : 'Valor dos pedidos em risco levantado na Revisão Semanal. Sem ele, o painel mostra os pedidos em atraso do ERP.',
                unitHint: 'Valor em R$.', unit: 'money', focus: current.month,
                months: [{ label: NAMES[index], month: current.month, value: entry.values[index], title: typedBy(entry, index) }],
                note: entry.notes[index] || '', notePlaceholder: 'Ex.: Revisão Semanal de 01/12', url: config.save_url,
                payload: (values, note) => ({ ano: current.year, [name]: values, notas: { [name]: note } }),
                done: () => `${name === 'oportunidades' ? 'Oportunidades abertas' : 'Pedidos em risco'} de ${current.month_label}: valor salvo.`,
            });
        }
        // Célula "Meta mês" do Painel: o botão onde falta a meta; o lápis onde ela foi digitada.
        function goalCell(row) {
            if (monthClosed) return finite(row.goal) ? { content: show(row.unit, row.goal), title: `${show(row.unit, row.goal, true)} · ${closedLabel(closedInfo)}` } : { content: '–' };
            const target = goalTarget(row);
            const origin = (row.goal_origin || [])[month - 1];
            if (!finite(row.goal)) {
                if (!target) return { content: '–' };
                const node = document.createElement('span');
                fillButton(node, 'preencher', () => openGoal(target, month), {
                    title: target === row.key ? `Preencher a meta de ${row.tab.toLowerCase()}` : `Preencher a meta de ${byKey[target].tab.toLowerCase()} (${row.tab.toLowerCase()} sai dela)`,
                });
                return { content: node };
            }
            if (origin === 'manual' && target === row.key) {
                const node = document.createElement('span');
                node.className = 'cm-manual';
                node.appendChild(document.createTextNode(show(row.unit, row.goal)));
                fillButton(node, 'editar', () => openGoal(row.key, month), { quiet: true, title: `Meta digitada: editar a meta de ${row.tab.toLowerCase()}` });
                return { content: node, title: `${show(row.unit, row.goal, true)} · meta digitada` };
            }
            return { content: show(row.unit, row.goal), title: show(row.unit, row.goal, true) };
        }

        // Acumulado de jan até o mês numa série (as regras de committee.accumulate).
        const ACC = { faturamento: 'sum', peso: 'sum', positivacao: 'avg', novos: 'sum', reativacao: 'sum', perdidos: 'avg', pedidos: 'sum' };
        const RATIO = { ticket: ['faturamento', 'pedidos'], preco: ['faturamento', 'peso'] };
        function accumulate(key, series, upto) {
            if (RATIO[key]) {
                const top = accumulate(RATIO[key][0], series, upto);
                const bottom = accumulate(RATIO[key][1], series, upto);
                return finite(top) && bottom ? top / bottom : null;
            }
            const values = byKey[key].series[series].slice(0, upto);
            if (!values.length || values.some((value) => !finite(value))) return null;
            const total = values.reduce((acc, value) => acc + value, 0);
            return ACC[key] === 'avg' ? total / values.length : total;
        }

        // ---- mini abas: Painel, uma por indicador, Dados e Roteiro (#aba=<chave> no endereço)
        const strip = byId('cmSheets');
        const tabs = [...strip.querySelectorAll('[data-cm-sheet]')];
        const sheetPanels = { painel: byId('cmSheet-painel'), indicador: byId('cmSheetIndicator'), dados: byId('cmSheet-dados'), roteiro: byId('cmSheet-roteiro') };
        const chips = [...document.querySelectorAll('.mx-page-head a.mx-chip, .cm-toolbar a.mx-chip')];
        let sheet = 'painel';
        const fromHash = () => {
            const params = new URLSearchParams(window.location.hash.slice(1));
            return params.get('aba') || params.get('indicador');
        };
        function keepHash() {
            const hash = sheet === 'painel' ? '' : `#aba=${sheet}`;
            try { window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}${hash}`); } catch (error) { /* sem histórico */ }
            // Trocar de mês ou de ano mantém a aba aberta.
            chips.forEach((chip) => { chip.href = `${chip.href.split('#')[0]}${hash}`; });
        }
        function openSheet(key, options = {}) {
            const tab = tabs.find((item) => item.dataset.cmSheet === key) || tabs[0];
            sheet = tab.dataset.cmSheet;
            const indicator = !!byKey[sheet];
            tabs.forEach((item) => {
                const on = item === tab;
                item.classList.toggle('is-active', on);
                item.setAttribute('aria-selected', on ? 'true' : 'false');
                item.tabIndex = on ? 0 : -1;
            });
            Object.entries(sheetPanels).forEach(([name, node]) => { if (node) node.hidden = indicator ? name !== 'indicador' : name !== sheet; });
            if (indicator) {
                sheetPanels.indicador.setAttribute('aria-labelledby', tab.id);
                select(sheet);
            }
            if (sheet === 'dados') renderData();
            if (sheet === 'painel') trend.draw();
            // A aba escolhida fica à vista na faixa (rolagem lateral no celular), sem mexer na página.
            if (strip.scrollWidth > strip.clientWidth) strip.scrollLeft = Math.max(tab.offsetLeft - (strip.clientWidth - tab.offsetWidth) / 2, 0);
            if (options.focus) tab.focus({ preventScroll: true });
            if (options.scroll) strip.scrollIntoView({ behavior: L.reduceMotion ? 'auto' : 'smooth', block: 'start' });
            keepHash();
        }
        tabs.forEach((tab) => tab.addEventListener('click', () => openSheet(tab.dataset.cmSheet)));
        strip.addEventListener('keydown', (event) => {
            const index = tabs.indexOf(document.activeElement);
            const moves = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: tabs.length - 1 };
            if (index < 0 || !(event.key in moves)) return;
            event.preventDefault();
            openSheet(tabs[(moves[event.key] + tabs.length) % tabs.length].dataset.cmSheet, { focus: true });
        });
        document.addEventListener('click', (event) => {
            const link = event.target.closest('[data-cm-open]');
            if (!link) return;
            event.preventDefault();
            openSheet(link.dataset.cmOpen, { scroll: true, focus: true });
        });
        window.addEventListener('hashchange', () => { const key = fromHash(); if (key && key !== sheet) openSheet(key); });

        // ---- Painel: cards de status
        const tiles = byId('cmStatusTiles');
        const counts = { no_alvo: 0, atencao: 0, abaixo: 0, sem_meta: 0 };
        rows.forEach((row) => { if (row.status in counts) counts[row.status] += 1; });
        const statusDrill = (status, label) => () => listResult(`${label} · ${data.month_label}`, 'Indicadores do mês com este status',
            [{ key: 'label', label: 'Indicador' }, { key: 'real', label: 'Real' }, { key: 'goal', label: 'Meta' }, { key: 'rm', label: 'R/M' }, { key: 'note', label: 'Justificativa', wrap: true }],
            rows.filter((row) => row.status === status).map((row) => ({ label: row.label, real: show(row.unit, row.real, true), goal: show(row.unit, row.goal, true), rm: signedPct(row.rm), note: row.note.text || '—' })));
        const STATUS_TILES = [
            ['no_alvo', 'No alvo', '--mx-good', 'good'], ['atencao', 'Atenção', '--mx-warn', 'warn'], ['abaixo', 'Abaixo', '--mx-bad', 'bad'], ['sem_meta', 'Sem meta', '--mx-faint', null],
        ];
        const actions = data.actions || [];
        const actionColumns = [
            { key: 'number', label: 'Nº', type: 'int' }, { key: 'kind', label: 'Tipo' }, { key: 'subject', label: 'Assunto', wrap: true },
            { key: 'responsible', label: 'Responsável' }, { key: 'board', label: 'Diretoria' }, { key: 'deadline', label: 'Prazo', type: 'date' }, { key: 'status', label: 'Status' },
        ];
        const actionRow = (item) => ({ number: item.number, kind: item.kind_label, subject: item.subject, responsible: item.responsible, board: item.board, deadline: item.deadline, status: item.status_label, __tone: item.overdue ? 'bad' : null });
        // Justificativa obrigatória só no que está abaixo da meta ("Abaixo" ou "Atenção"); o pé dos cards conta as que faltam.
        const missingNotes = (status) => rows.filter((row) => row.status === status && row.note_required && !row.note.text).length;
        function renderStatusTiles() {
            tiles.replaceChildren();
            if (!data.running) {
                STATUS_TILES.forEach(([status, label, accent, tone]) => {
                    let foot = 'indicadores no mês';
                    if (branch) foot = status === 'sem_meta' ? 'sem meta para a filial' : `indicadores de ${branch.name} no mês`;
                    else if (status === 'abaixo') foot = `${missingNotes('abaixo')} sem justificativa · ${rows.filter((row) => row.status === 'abaixo' && !row.note.action).length} sem ação vinculada`;
                    else if (status === 'atencao' && missingNotes('atencao')) foot = `${missingNotes('atencao')} sem a justificativa obrigatória`;
                    else if (status === 'no_alvo') foot = 'justificativa opcional';
                    else if (status === 'sem_meta') foot = monthClosed ? 'mês fechado' : canEdit ? 'botão "preencher" na coluna Meta' : 'sem meta digitada';
                    tile(tiles, { label, value: N0.format(counts[status]), accent, tone: counts[status] ? tone : null, foot, drill: statusDrill(status, label), help: 'status' });
                });
            }
            tile(tiles, {
                label: 'Ações em aberto', value: N0.format(data.counters.open), accent: '--mx-chart-1',
                foot: `${data.counters.overdue} com prazo vencido`, tone: data.counters.overdue ? 'bad' : null,
                drill: () => listResult('Ações e decisões em aberto', 'Aberto ou em andamento', actionColumns, actions.filter((item) => item.open).map(actionRow)),
                actions: () => [{ label: 'Abrir Ações e decisões', href: config.actions_url }],
            });
        }
        renderStatusTiles();

        // ---- Painel: evolução dos indicadores (linhas; cada um marca o que quer ver)
        /* Um eixo só. Os indicadores têm unidades diferentes (R$, t, clientes, pedidos, R$/kg), então a medida põe todos
           na mesma escala: índice (média mensal do ano anterior = 100), % da meta ou variação contra o ano anterior;
           "Valor real" só quando os marcados têm a mesma unidade. A cor fica com o indicador enquanto ele estiver
           marcado (marcar ou desmarcar outro não repinta ninguém). Os valores reais vão na dica e na tabela (⋯). */
        const trend = (() => {
            const root = byId('cmTrend');
            if (!root) return { draw() {} };
            const prev = year - 1;
            // "v2": as linhas do pedido entraram (e vêm marcadas na primeira visita depois disso).
            const STORE = 'cm-trend-v2';
            const SLOTS = 8;  // cores validadas no claro e no escuro; da 9ª linha em diante as cores repetem, tracejadas
            const UNIT_OF = {
                faturamento: 'R$', faturamento_pedido: 'R$', peso: 't', peso_pedido: 't', positivacao: 'clientes', novos: 'clientes', reativacao: 'clientes',
                perdidos: 'clientes', pedidos: 'pedidos', ticket: 'R$/pedido', preco: 'R$/kg',
            };
            // As linhas possíveis: os 9 indicadores e, logo depois do faturamento e do peso, o pedido das notas (sem meta).
            const lines = rows.flatMap((row) => (row.order ? [row, {
                key: `${row.key}_pedido`, tab: ORDER_LABEL[row.key], label: ORDER_LABEL[row.key], unit: row.unit, dir: 'up', drillKey: row.key,
                series: { real: row.order.series.real, previous: row.order.series.previous, previous2: row.order.series.previous2, goal: [] },
            }] : [row]));
            const lineByKey = Object.fromEntries(lines.map((line) => [line.key, line]));
            const MEASURES = [
                { key: 'indice', label: 'Índice', title: `Valor do mês ÷ média mensal de ${prev} × 100` },
                { key: 'meta', label: '% da meta', title: 'Real ÷ meta do mês' },
                { key: 'ano', label: `vs ${prev}`, title: `Real ÷ mesmo mês de ${prev} − 1` },
                { key: 'valor', label: 'Valor real', title: 'Os números do indicador: só com indicadores da mesma unidade' },
            ];
            const capital = (text) => text.replace(/^./, (letter) => letter.toUpperCase());
            const todayText = String(data.today || '');
            const runningIndex = Number(todayText.slice(0, 4)) === year ? Number(todayText.slice(5, 7)) - 1 : -1;
            // Base do índice: a média mensal do ano anterior (só os meses com dado).
            const baseOf = Object.fromEntries(lines.map((row) => {
                const list = (row.series.previous || []).filter(finite);
                const average = list.length ? list.reduce((sum, value) => sum + value, 0) / list.length : null;
                return [row.key, average > 0 ? average : null];
            }));

            // O que estava marcado volta na próxima visita (só neste navegador).
            let measure = 'indice';
            const slots = new Map();  // indicador -> posição da cor, na ordem em que foi marcado
            let saved = null;
            try { saved = JSON.parse(window.localStorage.getItem(STORE) || 'null'); } catch (error) { saved = null; }
            if (saved && MEASURES.some((item) => item.key === saved.measure)) measure = saved.measure;
            if (saved && Array.isArray(saved.keys)) {
                saved.keys.forEach((pair) => {
                    const [key, slot] = Array.isArray(pair) ? pair : [];
                    if (lineByKey[key] && Number.isInteger(slot) && slot >= 1 && slot <= SLOTS * 2 && ![...slots.values()].includes(slot)) slots.set(key, slot);
                });
            } else {
                ['faturamento', 'faturamento_pedido', 'peso', 'peso_pedido'].filter((key) => lineByKey[key]).forEach((key, index) => slots.set(key, index + 1));
            }
            const save = () => {
                try { window.localStorage.setItem(STORE, JSON.stringify({ measure, keys: [...slots] })); } catch (error) { /* sem armazenamento: vale só nesta visita */ }
            };
            const freeSlot = () => {
                const used = new Set(slots.values());
                for (let slot = 1; slot <= SLOTS * 2; slot += 1) if (!used.has(slot)) return slot;
                return SLOTS * 2;
            };
            const hue = (key) => `var(--cm-s${(((slots.get(key) || 1) - 1) % SLOTS) + 1})`;
            const dashed = (key) => slots.get(key) > SLOTS;
            const selected = () => lines.filter((row) => slots.has(row.key));
            const sameUnit = () => slots.size > 0 && new Set([...slots.keys()].map((key) => UNIT_OF[key])).size === 1;
            const effective = () => (measure === 'valor' && !sameUnit() ? 'indice' : measure);
            const measureLabel = (kind) => MEASURES.find((item) => item.key === kind).label;

            // O mês em andamento fica fora das linhas: o parcial despencaria no fim e achataria a escala (a dica mostra o parcial).
            function valueOf(row, index, kind) {
                const real = row.series.real[index];
                if (!finite(real) || index === runningIndex) return null;
                if (kind === 'valor') return real;
                if (kind === 'indice') return baseOf[row.key] ? (real / baseOf[row.key]) * 100 : null;
                if (kind === 'meta') {
                    const goal = row.series.goal[index];
                    return finite(goal) && goal > 0 ? (real / goal) * 100 : null;
                }
                const before = row.series.previous[index];
                return finite(before) && before > 0 ? (real / before - 1) * 100 : null;
            }
            const signedText = (value, format) => `${value > 0 ? '+' : value < 0 ? '−' : ''}${format.format(Math.abs(value))}%`;
            function valueText(row, value, kind) {
                if (!finite(value)) return '–';
                if (kind === 'valor') return show(row.unit, value);
                if (kind === 'indice') return N1.format(value);
                if (kind === 'meta') return `${N1.format(value)}%`;
                return signedText(value, N1);
            }
            function tickText(value, kind, unit) {
                if (kind === 'indice') return N0.format(value);
                if (kind === 'meta') return `${N0.format(value)}%`;
                if (kind === 'ano') return signedText(value, N0);
                if (value === 0) return '0';
                if (unit === 'money') return money(value);
                if (unit === 'kg') return tons(value);
                if (unit === 'price') return `R$ ${N2.format(value)}`;
                return N0.format(value);
            }
            // Eixo em passos redondos; o índice e a % da meta sempre mostram o 100, a variação mostra o 0 e o valor parte do 0.
            function scaleFor(values, kind) {
                const anchor = kind === 'indice' || kind === 'meta' ? 100 : 0;
                let lo = Math.min(...values, anchor);
                let hi = Math.max(...values, anchor);
                if (hi - lo < 1e-9) { lo -= 1; hi += 1; }
                const raw = (hi - lo) / 4;
                const power = 10 ** Math.floor(Math.log10(raw));
                const step = ([1, 2, 2.5, 5, 10].find((item) => item * power >= raw) || 10) * power;
                return { lo: Math.floor(lo / step + 1e-9) * step, hi: Math.ceil(hi / step - 1e-9) * step, step };
            }

            // ---- controles: a medida (um eixo só) e os indicadores (caixas de marcar com a cor da linha)
            const controls = h('div', 'cm-trend-controls', null, root);
            const measureRow = h('div', 'cm-trend-row', null, controls);
            h('span', 'mx-toolbar-label', 'Medida', measureRow);
            const measureNode = h('div', 'mx-segment-toggle cm-trend-measure', null, measureRow);
            measureNode.setAttribute('role', 'group');
            measureNode.setAttribute('aria-label', 'Medida do gráfico');
            const measureButtons = MEASURES.map((item) => {
                const button = h('button', null, item.label, measureNode);
                button.type = 'button';
                button.dataset.measure = item.key;
                button.title = item.title;
                button.addEventListener('click', () => {
                    measure = item.key;
                    save();
                    render();
                });
                return button;
            });
            const pick = h('div', 'cm-trend-row cm-trend-pick', null, controls);
            pick.setAttribute('role', 'group');
            pick.setAttribute('aria-label', 'Indicadores no gráfico');
            const items = new Map();
            lines.forEach((row) => {
                const label = h('label', `cm-trend-item${row.drillKey ? ' is-order' : ''}`, null, pick);
                const box = h('input', null, null, label);
                box.type = 'checkbox';
                box.value = row.key;
                const key = h('i', 'cm-trend-key', null, label);
                key.setAttribute('aria-hidden', 'true');
                h('span', null, row.tab, label);
                const tag = h('small', 'cm-trend-tag', null, label);
                box.addEventListener('change', () => {
                    if (box.checked) slots.set(row.key, freeSlot());
                    else slots.delete(row.key);
                    save();
                    render();
                });
                label.addEventListener('pointerenter', () => { if (slots.has(row.key)) emphasize(row.key); });
                label.addEventListener('pointerleave', () => emphasize(null));
                items.set(row.key, { label, box, key, tag });
            });
            const quick = h('span', 'cm-trend-quick', null, pick);
            const markAll = h('button', null, 'Marcar todos', quick);
            markAll.type = 'button';
            markAll.addEventListener('click', () => {
                lines.forEach((row) => { if (!slots.has(row.key)) slots.set(row.key, freeSlot()); });
                save();
                render();
            });
            const clearAll = h('button', null, 'Limpar', quick);
            clearAll.type = 'button';
            clearAll.addEventListener('click', () => {
                slots.clear();
                save();
                render();
            });

            const plot = h('div', 'mx-live-chart cm-trend-plot', null, root);
            const canvas = h('div', 'mx-live-plot', null, plot);
            const tip = h('div', 'mx-live-tip cm-trend-tip', null, plot);
            tip.hidden = true;
            const note = h('p', 'cm-trend-note', null, root);
            note.setAttribute('aria-live', 'polite');

            // ---- destaque: a linha mais próxima do ponteiro (ou a do item da legenda sob o mouse); as outras esmaecem
            let view = null;      // o último desenho: escalas, séries e camadas
            let active = null;    // linha em destaque agora
            let lastKey = null;   // a última linha apontada: é a que o "Expandir dados" abre
            function emphasize(key) {
                active = key && slots.has(key) ? key : null;
                items.forEach((item, itemKey) => item.label.classList.toggle('is-active', itemKey === active));
                if (!view) return;
                view.svg.classList.toggle('has-active', !!active && view.series.length > 1);
                view.groups.forEach((group, groupKey) => group.classList.toggle('is-active', groupKey === active));
            }
            const hideTip = () => { tip.hidden = true; };
            const partialRows = (index) => (index === runningIndex ? selected().filter((row) => finite(row.series.real[index])) : []);
            const describe = (index, kind, series) => {
                if (index === runningIndex) {
                    const partial = partialRows(index).map((row) => `${row.tab} ${show(row.unit, row.series.real[index], true)}`);
                    return `${capital(NAMES[index])} de ${year}: em andamento, fora das linhas${partial.length ? `; parcial até hoje: ${partial.join('; ')}` : ''}`;
                }
                const parts = series.filter((item) => finite(item.values[index])).map((item) => `${item.row.tab} ${valueText(item.row, item.values[index], kind)}`
                    + (kind === 'valor' ? '' : ` (${show(item.row.unit, item.row.series.real[index], true)})`));
                return `${capital(NAMES[index])} de ${year}: ${parts.length ? parts.join('; ') : 'sem dado'}`;
            };
            function showTip(index, at, partial) {
                const { kind, x, width, pad, svg } = view;
                tip.replaceChildren();
                h('strong', 'cm-trend-tip-head', `${capital(NAMES[index])} de ${year}`, tip);
                const flags = [];
                if (index === month - 1) flags.push('mês em análise');
                if (index === runningIndex) flags.push('em andamento: fora das linhas; parcial até hoje');
                if (closedMonths.has(index + 1)) flags.push('mês fechado');
                if (flags.length) h('span', 'cm-trend-tip-flag', flags.join(' · '), tip);
                partial.forEach((row) => {
                    const line = h('span', 'cm-trend-tip-row', null, tip);
                    const key = h('i', `cm-trend-key${dashed(row.key) ? ' is-dashed' : ''}`, null, line);
                    key.style.setProperty('--cm-line', hue(row.key));
                    h('strong', null, show(row.unit, row.series.real[index]), line);
                    h('span', null, row.tab, line);
                });
                // O valor na frente, o nome depois; o real ao lado quando a medida não é ele.
                [...at].sort((a, b) => b.values[index] - a.values[index]).forEach(({ row, values }) => {
                    const line = h('span', `cm-trend-tip-row${row.key === active ? ' is-active' : ''}`, null, tip);
                    const key = h('i', `cm-trend-key${dashed(row.key) ? ' is-dashed' : ''}`, null, line);
                    key.style.setProperty('--cm-line', hue(row.key));
                    h('strong', null, valueText(row, values[index], kind), line);
                    h('span', null, row.tab, line);
                    if (kind !== 'valor') h('span', 'cm-trend-tip-real', show(row.unit, row.series.real[index]), line);
                });
                const missing = partial.length ? [] : view.series.filter((item) => !finite(item.values[index])).map((item) => item.row.tab);
                if (missing.length) h('span', 'cm-trend-tip-flag', `Sem ${kind === 'meta' ? 'meta' : 'dado'}: ${missing.join(', ')}`, tip);
                if (lastKey && lineByKey[lastKey]) h('span', 'mx-live-tip-hint', `Botão direito: expandir dados de ${lineByKey[lastKey].tab}`, tip);
                tip.hidden = false;
                // Ao lado da linha vertical (à direita; sem espaço, à esquerda), no alto do gráfico.
                const scale = svg.getBoundingClientRect().width / width;
                const anchor = x(index) * scale;
                tip.style.left = '0px';
                const tipWidth = tip.offsetWidth;
                const left = anchor + 14 + tipWidth <= plot.clientWidth ? anchor + 14 : Math.max(anchor - 14 - tipWidth, 4);
                tip.style.left = `${left}px`;
                tip.style.top = `${Math.max(pad.top * scale, 4)}px`;
            }
            function hover(index, pointerY) {
                if (!view) return;
                const { series, x, y, cross, marks } = view;
                const at = series.filter((item) => finite(item.values[index]));
                const partial = partialRows(index);
                marks.replaceChildren();
                if (!at.length && !partial.length) {
                    cross.setAttribute('opacity', 0);
                    hideTip();
                    emphasize(null);
                    return;
                }
                cross.setAttribute('x1', x(index));
                cross.setAttribute('x2', x(index));
                cross.setAttribute('opacity', 1);
                if (at.length) {
                    let nearest = at.find((item) => item.row.key === lastKey) || at[0];
                    if (pointerY != null) nearest = at.reduce((best, item) => (Math.abs(y(item.values[index]) - pointerY) < Math.abs(y(best.values[index]) - pointerY) ? item : best));
                    lastKey = nearest.row.key;
                    emphasize(lastKey);
                    at.forEach(({ row, values }) => {
                        const dot = svgNode('circle', { cx: x(index), cy: y(values[index]), r: row.key === lastKey ? 5 : 4, class: 'cm-trend-dot' }, marks);
                        dot.style.setProperty('--cm-line', hue(row.key));
                    });
                } else emphasize(null);
                showTip(index, at, partial);
            }
            function unhover() {
                if (!view) return;
                view.cross.setAttribute('opacity', 0);
                view.marks.replaceChildren();
                hideTip();
                emphasize(null);
            }

            // ---- desenho
            function draw() {
                const kind = effective();
                const width = Math.max(plot.clientWidth || root.clientWidth || 640, 280);
                const narrow = width < 560;
                const series = selected().map((row) => ({ row, values: SHORT.map((_, index) => valueOf(row, index, kind)) })).filter((item) => item.values.some(finite));
                // Rótulo no fim da linha até 4 linhas (com mais, a legenda e a dica dizem quem é quem).
                const labelled = !narrow && series.length > 0 && series.length <= 4;
                const height = narrow ? 230 : 290;
                const pad = { top: 16, right: labelled ? 150 : 16, bottom: 26, left: narrow ? 50 : 64 };
                canvas.replaceChildren();
                hideTip();
                const svg = svgNode('svg', { viewBox: `0 0 ${width} ${height}`, class: 'mx-live-svg cm-trend-svg', role: 'img' }, canvas);
                svg.setAttribute('aria-label', series.length ? `Evolução em ${year} (${measureLabel(kind)}): ${series.map((item) => item.row.tab).join(', ')}` : 'Nenhum indicador no gráfico');
                if (!series.length) {
                    view = null;
                    svgNode('text', { x: width / 2, y: height / 2, 'text-anchor': 'middle', class: 'cm-trend-empty' }, svg).textContent = slots.size
                        ? `Os indicadores marcados não têm ${kind === 'meta' ? 'meta' : 'dado'} nesta medida.` : 'Marque um ou mais indicadores acima para ver as linhas.';
                    return;
                }
                const plotW = width - pad.left - pad.right;
                const plotH = height - pad.top - pad.bottom;
                const slot = plotW / SHORT.length;
                const x = (index) => pad.left + slot * index + slot / 2;
                const scale = scaleFor(series.flatMap((item) => item.values.filter(finite)), kind);
                const y = (value) => pad.top + plotH - ((value - scale.lo) / (scale.hi - scale.lo)) * plotH;
                svgNode('rect', { x: x(month - 1) - slot / 2, y: pad.top, width: slot, height: plotH, rx: 4, class: 'cm-combo-band' }, svg);
                const ticks = Math.round((scale.hi - scale.lo) / scale.step);
                for (let step = 0; step <= ticks; step += 1) {
                    const value = scale.lo + step * scale.step;
                    const level = y(value);
                    svgNode('line', { x1: pad.left, x2: width - pad.right, y1: level, y2: level, class: 'mx-live-grid' }, svg);
                    svgNode('text', { x: pad.left - 6, y: level + 3, 'text-anchor': 'end', class: 'mx-live-axis' }, svg)
                        .textContent = tickText(Math.abs(value) < scale.step / 1e6 ? 0 : value, kind, series[0].row.unit);
                }
                if (kind !== 'valor') {
                    const reference = kind === 'ano' ? 0 : 100;
                    const level = y(reference);
                    svgNode('line', { x1: pad.left, x2: width - pad.right, y1: level, y2: level, class: 'cm-trend-ref' }, svg);
                    svgNode('text', { x: pad.left + 4, y: level - 4, class: 'cm-trend-ref-label' }, svg)
                        .textContent = kind === 'indice' ? `100 = média de ${prev}` : kind === 'meta' ? '100% = meta' : `0% = igual a ${prev}`;
                }
                SHORT.forEach((label, index) => {
                    const classes = ['mx-live-axis'];
                    if (index === month - 1) classes.push('cm-axis-on');
                    if (index === runningIndex) classes.push('cm-axis-running');
                    svgNode('text', { x: x(index), y: height - 8, 'text-anchor': 'middle', class: classes.join(' ') }, svg).textContent = label;
                });
                const groups = new Map();
                series.forEach(({ row, values }) => {
                    const group = svgNode('g', { class: `cm-trend-series${dashed(row.key) ? ' is-dashed' : ''}` }, svg);
                    group.style.setProperty('--cm-line', hue(row.key));
                    let path = '';
                    let open = false;
                    values.forEach((value, index) => {
                        if (!finite(value)) { open = false; return; }
                        path += `${open ? 'L' : 'M'}${x(index).toFixed(1)} ${y(value).toFixed(1)} `;
                        open = true;
                    });
                    if (path) svgNode('path', { d: path.trim(), class: 'cm-trend-line' }, group);
                    // Ponto do mês em análise e ponto solto (sem vizinho, não vira linha).
                    values.forEach((value, index) => {
                        if (!finite(value)) return;
                        if (index === month - 1 || (!finite(values[index - 1]) && !finite(values[index + 1]))) svgNode('circle', { cx: x(index), cy: y(value), r: 4, class: 'cm-trend-dot' }, group);
                    });
                    groups.set(row.key, group);
                });
                if (labelled) {
                    // Valor e nome no fim de cada linha; quando as linhas terminam juntas, os rótulos se afastam e um fio
                    // liga cada um à sua linha.
                    const bottom = pad.top + plotH;
                    const gap = 15;
                    const ends = series.map(({ row, values }) => {
                        let last = -1;
                        values.forEach((value, index) => { if (finite(value)) last = index; });
                        return last < 0 ? null : { row, last, value: values[last], at: y(values[last]), ty: y(values[last]) };
                    }).filter(Boolean).sort((a, b) => a.at - b.at);
                    ends.forEach((end, index) => { if (index) end.ty = Math.max(end.ty, ends[index - 1].ty + gap); });
                    for (let index = ends.length - 1; index >= 0; index -= 1) {
                        ends[index].ty = Math.min(ends[index].ty, index === ends.length - 1 ? bottom : ends[index + 1].ty - gap);
                    }
                    const labelX = width - pad.right + 14;
                    ends.forEach((end) => {
                        const group = groups.get(end.row.key);
                        svgNode('line', { x1: x(end.last) + 5, y1: end.at, x2: labelX - 4, y2: end.ty, class: 'cm-trend-leader' }, group);
                        svgNode('circle', { cx: x(end.last), cy: end.at, r: 4, class: 'cm-trend-dot' }, group);
                        const text = svgNode('text', { x: labelX, y: end.ty + 4, class: 'cm-trend-end' }, group);
                        svgNode('tspan', { class: 'is-value' }, text).textContent = valueText(end.row, end.value, kind);
                        svgNode('tspan', { dx: 5 }, text).textContent = end.row.tab;
                    });
                }
                const cross = svgNode('line', { x1: 0, x2: 0, y1: pad.top, y2: pad.top + plotH, class: 'cm-trend-cross', opacity: 0 }, svg);
                const marks = svgNode('g', { class: 'cm-trend-marks' }, svg);
                view = { svg, series, groups, x, y, kind, width, pad, cross, marks };
                SHORT.forEach((_label, index) => {
                    const hit = svgNode('rect', {
                        x: x(index) - slot / 2, y: pad.top, width: slot, height: plotH, fill: 'transparent', class: 'mx-live-hit', tabindex: 0,
                        'data-mx-index': index, 'aria-label': describe(index, kind, series),
                    }, svg);
                    const pointer = (event) => {
                        const box = svg.getBoundingClientRect();
                        hover(index, (event.clientY - box.top) * (width / box.width));
                    };
                    hit.addEventListener('pointerenter', pointer);
                    hit.addEventListener('pointermove', pointer);
                    hit.addEventListener('focus', () => hover(index, null));
                    hit.addEventListener('pointerleave', unhover);
                    hit.addEventListener('blur', unhover);
                    hit.addEventListener('keydown', (event) => {
                        const moves = { ArrowRight: index + 1, ArrowLeft: index - 1 };
                        if (!(event.key in moves)) return;
                        event.preventDefault();
                        const next = svg.querySelector(`.mx-live-hit[data-mx-index="${moves[event.key]}"]`);
                        if (next) next.focus();
                    });
                });
                emphasize(active);
            }

            function renderNote(kind) {
                const list = selected();
                const parts = [];
                if (measure === 'valor' && kind !== 'valor') parts.push('"Valor real" só com indicadores da mesma unidade (um sozinho, os de clientes juntos, ou o faturamento com o valor do pedido): por isso o gráfico está no índice.');
                if (list.some((row) => row.drillKey)) parts.push('Valor e peso do pedido: o pedido das notas do mês (sem meta, ficam fora da "% da meta").');
                if (kind === 'indice') parts.push(`Índice: valor do mês ÷ média mensal de ${prev} × 100 (acima de 100, acima de um mês médio de ${prev}).`);
                if (kind === 'meta') parts.push('% da meta: real ÷ meta do mês (100% = meta batida).');
                if (kind === 'ano') parts.push(`vs ${prev}: real ÷ mesmo mês de ${prev} − 1 (0% = igual).`);
                if (kind === 'valor' && list.length) parts.push(`Valores reais (${UNIT_OF[list[0].key]}).`);
                if (list.some((row) => row.dir === 'down')) parts.push('Clientes perdidos: quanto menor, melhor.');
                if (runningIndex >= 0) parts.push(`${capital(NAMES[runningIndex])} está em andamento e fica fora das linhas (a dica do mês mostra o parcial).`);
                if (closedMonths.size) parts.push('Meses fechados: valores do fechamento.');
                note.textContent = parts.join(' ');
            }
            function render() {
                const kind = effective();
                measureButtons.forEach((button) => {
                    const on = button.dataset.measure === kind;
                    button.classList.toggle('is-active', on);
                    button.setAttribute('aria-pressed', on ? 'true' : 'false');
                });
                items.forEach((item, key) => {
                    const on = slots.has(key);
                    item.box.checked = on;
                    item.key.style.setProperty('--cm-line', on ? hue(key) : 'var(--mx-border)');
                    item.key.classList.toggle('is-dashed', on && dashed(key));
                    const empty = !SHORT.some((_, index) => finite(valueOf(lineByKey[key], index, kind)));
                    item.tag.textContent = empty ? (kind === 'meta' ? 'sem meta' : kind === 'valor' ? 'sem dado' : 'sem base') : '';
                });
                renderNote(kind);
                draw();
            }

            // "Expandir dados" do mês abre os registros da última linha apontada (o nome vai no menu).
            const drillRow = (index) => {
                const row = lineByKey[lastKey];
                if (row && slots.has(row.key) && finite(row.series.real[index])) return row;
                return selected().find((item) => finite(item.series.real[index])) || null;
            };
            function tableView() {
                const kind = effective();
                const list = selected();
                const digits = (row) => (row.unit === 'int' ? 0 : row.unit === 'price' ? 2 : undefined);
                const columns = [{ key: 'month', label: 'Mês' }];
                list.forEach((row) => {
                    if (kind === 'valor') {
                        columns.push({ key: row.key, label: row.tab, type: VALUE_TYPE[row.unit] || 'dec', digits: digits(row) });
                        return;
                    }
                    columns.push({ key: `${row.key}__m`, label: `${row.tab} · ${measureLabel(kind)}`, type: kind === 'indice' ? 'dec' : 'pct100', digits: 1 });
                    columns.push({ key: `${row.key}__r`, label: `${row.tab} · real`, type: VALUE_TYPE[row.unit] || 'dec', digits: digits(row) });
                });
                return {
                    columns,
                    rows: SHORT.map((label, index) => {
                        const line = { month: `${label}/${year}${index === runningIndex ? ' (parcial)' : ''}`, __index: index };
                        list.forEach((row) => {
                            if (kind === 'valor') line[row.key] = row.series.real[index];
                            else {
                                line[`${row.key}__m`] = valueOf(row, index, kind);
                                line[`${row.key}__r`] = row.series.real[index];
                            }
                        });
                        return line;
                    }),
                };
            }
            D.attach(plot, {
                name: 'Evolução dos indicadores',
                label: (index) => { const row = drillRow(index); return `${row ? `${row.tab} · ` : ''}${SHORT[index]}/${year}`; },
                table: tableView,
                // O pedido abre o "Expandir dados" do faturamento (ou do peso): as tabelas de lá trazem o pedido ao lado.
                drill: (index) => D.fetchJSON(detailUrl(drillRow(index).drillKey || drillRow(index).key, false, year, index + 1)),
                canDrill: (index) => !!drillRow(index),
                actions: (index) => {
                    const row = drillRow(index);
                    const sheet = row ? byKey[row.drillKey || row.key] : null;
                    const list = sheet ? [{ label: `Abrir a aba ${sheet.tab}`, href: `#aba=${sheet.key}` }] : [];
                    if (index + 1 !== month && selected().some((item) => finite(item.series.real[index]))) list.push({ label: `Analisar ${NAMES[index]}`, href: `?ano=${year}&mes=${index + 1}${branchQuery}` });
                    return list;
                },
            });
            if (window.ResizeObserver) {
                let last = plot.clientWidth;
                new ResizeObserver(() => {
                    if (Math.abs(plot.clientWidth - last) > 8) {
                        last = plot.clientWidth;
                        draw();
                    }
                }).observe(plot);
            }
            render();
            return { draw };
        })();

        // Botão "justificar" na tabela: obrigatório (vermelho) no que está abaixo da meta; discreto e opcional no resto.
        function noteButton(parent, row) {
            const required = !!row.note_required;
            const button = h('button', `cm-note-btn${required ? ' is-required' : ''}`, required ? 'justificar · obrigatória' : '+ justificar', parent);
            button.type = 'button';
            button.title = required ? `Justificativa obrigatória: ${row.tab} está abaixo da meta` : `Justificativa opcional${row.status === 'no_alvo' ? ': o que explica o bom resultado' : ''}`;
            button.addEventListener('click', (event) => {
                event.stopPropagation();
                openSheet(row.key);
                noteText.focus();
            });
        }

        // ---- Painel: tabela dos 9 indicadores (o clique abre a aba do indicador)
        const table = byId('cmIndicators');
        const columns = [
            { label: 'Indicador' }, { label: 'Real mês', num: true, help: 'real_mes' }, { label: 'Meta mês', num: true, help: 'meta_mes' }, { label: 'R/M', num: true, help: 'rm' },
            { label: `vs ${SHORT[month - 1]}/${String(year - 1).slice(2)}`, num: true, help: 'vs_ano' },
            { label: 'Real acum.', num: true, className: 'cm-acc', help: 'real_acum' }, { label: 'Meta acum.', num: true, className: 'cm-acc', help: 'meta_acum' },
            { label: 'R/M acum.', num: true, className: 'cm-acc', help: 'rm_acum' },
            { label: `Acum. vs ${year - 1}`, num: true, className: 'cm-acc', help: 'acum_vs' }, { label: 'Status', help: 'status' }, { label: 'Justificativa' }, { label: 'Ação' },
        ];
        let selected = null;
        // Linha do pedido embaixo do faturamento e do peso: o mês, o ano anterior e o acumulado (sem meta nem status).
        function orderSubRow(row, index) {
            const order = row.order;
            const label = h('span', 'cm-indicator cm-order-label', `↳ ${ORDER_LABEL[row.key]}`);
            label.appendChild(helpButton('pedido', ORDER_LABEL[row.key]));
            const acc = 2 * index + 1;
            return {
                index: 2 * index,
                className: 'cm-order-row',
                cells: [
                    { content: label, title: `${ORDER_RULE[0]}\nClique: abrir a aba ${row.tab}` },
                    { content: show(row.unit, order.real), title: orderTitle(row, order.real, row.real) },
                    { content: '' }, { content: '' },
                    { content: signedPct(order.vs_previous), title: `${year - 1}: ${show(row.unit, order.previous, true)}`, className: toneClass(row, order.vs_previous) },
                    { content: show(row.unit, order.acc_real), title: orderTitle(row, order.acc_real, row.acc_real), index: acc },
                    { content: '', index: acc }, { content: '', index: acc },
                    { content: signedPct(order.acc_vs_previous), index: acc, title: `${year - 1}: ${show(row.unit, order.acc_previous, true)}`, className: toneClass(row, order.acc_vs_previous) },
                    { content: `faturado × pedido ${signedPct(vsOrder(row.real, order.real))}`, className: 'cm-order-gap', title: 'Real do mês ÷ pedido das notas do mês − 1' },
                    { content: '' }, { content: '' },
                ],
            };
        }
        function renderIndicators() {
            const tableRows = rows.flatMap((row, index) => {
                const label = document.createElement('span');
                label.className = 'cm-indicator';
                h('span', `cm-dir is-${row.dir}`, row.dir === 'down' ? '↓' : '↑', label);
                label.appendChild(document.createTextNode(` ${row.label}`));
                const status = document.createElement('span');
                badge(TONE[row.status] || 'info', row.status_label, status);
                const note = document.createElement('span');
                note.className = 'cm-note-cell';
                if (row.note.text) note.textContent = row.note.text;
                else if (notesOff) note.textContent = '—';
                else noteButton(note, row);
                let action = '—';
                if (row.note.action) {
                    action = document.createElement('a');
                    action.href = `${config.actions_url}#acao=${row.note.action}`;
                    action.textContent = `nº ${row.note.action}`;
                } else if (row.status === 'abaixo' && !branch) {
                    action = document.createElement('span');
                    badge('bad', 'falta', action);
                }
                const acc = 2 * index + 1;
                const main = {
                    index: 2 * index,
                    className: [row.key === selected ? 'is-selected' : '', `is-${TONE[row.status] || 'info'}`].join(' '),
                    cells: [
                        { content: label, title: `${row.definition}\nClique: abrir a aba ${row.tab}` },
                        { content: show(row.unit, row.real), title: show(row.unit, row.real, true) },
                        goalCell(row),
                        { content: signedPct(row.rm), className: toneClass(row, row.rm) },
                        { content: signedPct(row.vs_previous), title: `${year - 1}: ${show(row.unit, row.previous, true)}`, className: toneClass(row, row.vs_previous) },
                        { content: show(row.unit, row.acc_real), title: show(row.unit, row.acc_real, true), index: acc },
                        { content: show(row.unit, row.acc_goal), title: show(row.unit, row.acc_goal, true), index: acc },
                        { content: signedPct(row.acc_rm), index: acc, className: toneClass(row, row.acc_rm) },
                        { content: signedPct(row.acc_vs_previous), index: acc, title: `${year - 1}: ${show(row.unit, row.acc_previous, true)}`, className: toneClass(row, row.acc_vs_previous) },
                        { content: status },
                        { content: note, title: row.note.text ? `${row.note.text}${row.note.by ? `\n— ${row.note.by}, ${row.note.at}` : ''}` : '' },
                        { content: action },
                    ],
                };
                return row.order ? [main, orderSubRow(row, index)] : [main];
            });
            drawTable(table, columns, tableRows, { clickable: true, className: 'cm-indicators' });
        }
        onRows(table, (index) => {
            const row = rows[Math.floor(index / 2)];
            if (row) openSheet(row.key, { scroll: true });
        });
        D.attach(table, {
            label: (index) => { const row = rows[Math.floor(index / 2)]; return row ? `${row.label}${index % 2 ? ' · acumulado' : ''}` : ''; },
            table: () => ({
                columns: [
                    { key: 'label', label: 'Indicador' }, { key: 'real', label: 'Real mês' }, { key: 'goal', label: 'Meta mês' }, { key: 'rm', label: 'R/M' },
                    { key: 'previous', label: `${SHORT[month - 1]}/${year - 1}` }, { key: 'acc_real', label: 'Real acum.' }, { key: 'acc_goal', label: 'Meta acum.' },
                    { key: 'acc_rm', label: 'R/M acum.' }, { key: 'status', label: 'Status' }, { key: 'note', label: 'Justificativa', wrap: true }, { key: 'action', label: 'Ação nº' },
                ],
                rows: rows.flatMap((row, index) => [{
                    label: row.label, real: show(row.unit, row.real, true), goal: show(row.unit, row.goal, true), rm: signedPct(row.rm),
                    previous: show(row.unit, row.previous, true), acc_real: show(row.unit, row.acc_real, true), acc_goal: show(row.unit, row.acc_goal, true),
                    acc_rm: signedPct(row.acc_rm), status: row.status_label, note: row.note.text, action: row.note.action || '', __index: 2 * index,
                    __tone: row.status === 'abaixo' ? 'bad' : row.status === 'atencao' ? 'warn' : null,
                }, ...(row.order ? [{
                    label: `↳ ${ORDER_LABEL[row.key]}`, real: show(row.unit, row.order.real, true), goal: '', rm: '', previous: show(row.unit, row.order.previous, true),
                    acc_real: show(row.unit, row.order.acc_real, true), acc_goal: '', acc_rm: '', status: `faturado × pedido ${signedPct(vsOrder(row.real, row.order.real))}`,
                    note: '', action: '', __index: 2 * index,
                }] : [])]),
            }),
            drill: (index) => D.fetchJSON(detailUrl(rows[Math.floor(index / 2)].key, index % 2 === 1)),
            canDrill: (index) => { const row = rows[Math.floor(index / 2)]; return !!row && finite(index % 2 ? row.acc_real : row.real); },
            actions: (index) => { const row = rows[Math.floor(index / 2)]; return row ? [{ label: `Abrir a aba ${row.tab}`, href: `#aba=${row.key}` }] : []; },
        });

        // ---- aba do indicador: cards, gráfico, tabela, definição, justificativa e composição
        let detail = rows[0];
        const YEARS = [['previous2', year - 2, '--cm-year-2', 'cm-bar-2'], ['previous', year - 1, '--cm-year-1', 'cm-bar-1'], ['real', year, '--cm-year-0', 'cm-bar-0']];
        const axisText = (value) => {
            if (detail.unit === 'money') return money(value);
            if (detail.unit === 'kg') return tons(value);
            if (detail.unit === 'price') return `R$ ${N2.format(value)}`;
            return Number.isInteger(Math.round(value * 1000) / 1000) ? N0.format(value) : N1.format(value);
        };
        // Rótulo acima da coluna: o valor resumido ("R$ 20,0 mi", "R$ 35,8 mil", "1.247 t", "201", "R$ 25,95").
        const shortValue = (value) => {
            const abs = Math.abs(value);
            if (detail.unit === 'money') return abs >= 1e6 ? `R$ ${N1.format(value / 1e6)} mi` : abs >= 1e3 ? `R$ ${N1.format(value / 1e3)} mil` : `R$ ${N0.format(value)}`;
            if (detail.unit === 'kg') return abs >= 1000 ? `${N0.format(value / 1000)} t` : `${N0.format(value)} kg`;
            if (detail.unit === 'price') return `R$ ${N2.format(value)}`;
            return Number.isInteger(value) ? N0.format(value) : N1.format(value);
        };
        const chart = comboChart(byId('cmDetailChart'), {
            name: 'Indicador mês a mês',
            axis: axisText,
            label: shortValue,
            describe: (index) => `${NAMES[index]}: real ${show(detail.unit, detail.series.real[index], true)}, meta ${show(detail.unit, detail.series.goal[index], true)}`
                + (detail.order ? `, pedido ${show(detail.unit, detail.order.series.real[index], true)}` : ''),
            tip: (index) => {
                const series = detail.series;
                const lines = [{ text: `${NAMES[index].replace(/^./, (letter) => letter.toUpperCase())}`, strong: true }];
                [...YEARS].reverse().forEach(([key, label, color]) => lines.push({ text: `Real ${label}: ${show(detail.unit, series[key][index], true)}`, swatch: color }));
                if (finite(series.goal[index])) lines.push({ text: `Meta ${year}: ${show(detail.unit, series.goal[index], true)}`, swatch: '--cm-goal' });
                if (detail.order && finite(detail.order.series.real[index])) {
                    const ordered = detail.order.series.real[index];
                    lines.push({ text: `${ORDER_LABEL[detail.key]} ${year}: ${show(detail.unit, ordered, true)}`, swatch: '--cm-order' });
                    if (finite(series.real[index]) && ordered) lines.push({ text: `Faturado × pedido: ${signedPct(series.real[index] / ordered - 1)}` });
                }
                if (finite(series.real[index]) && series.goal[index]) lines.push({ text: `R/M: ${signedPct(series.real[index] / series.goal[index] - 1)}` });
                if (finite(series.real[index]) && series.previous[index]) lines.push({ text: `${year} × ${year - 1}: ${signedPct(series.real[index] / series.previous[index] - 1)}` });
                if (index + 1 !== month && finite(series.real[index])) lines.push({ text: 'Clique: analisar este mês' });
                if (finite(series.real[index])) lines.push({ text: D.hint || 'Botão direito: expandir dados', hint: true });
                return lines;
            },
            onSelect: (index) => { if (index + 1 !== month && finite(detail.series.real[index])) window.location.href = `?ano=${year}&mes=${index + 1}${branchQuery}#aba=${detail.key}`; },
            table: () => ({
                columns: [{ key: 'month', label: 'Mês' }, ...[...YEARS].reverse().map(([key, label]) => ({ key, label: `Real ${label}`, type: VALUE_TYPE[detail.unit] || 'dec' })),
                    { key: 'goal', label: `Meta ${year}`, type: VALUE_TYPE[detail.unit] || 'dec' },
                    ...(detail.order ? [{ key: 'order', label: `${ORDER_LABEL[detail.key]} ${year}`, type: VALUE_TYPE[detail.unit] || 'dec' }] : [])],
                rows: SHORT.map((label, index) => ({
                    month: label, real: detail.series.real[index], previous: detail.series.previous[index], previous2: detail.series.previous2[index], goal: detail.series.goal[index],
                    order: detail.order ? detail.order.series.real[index] : null, __index: index,
                })),
            }),
            drill: (index) => D.fetchJSON(detailUrl(detail.key, false, year, index + 1)),
            canDrill: (index) => finite(detail.series.real[index]),
        });
        const detailTable = byId('cmDetailTable');
        const facts = byId('cmDetailFacts');
        const noteText = byId('cmNoteText');
        const noteStatus = byId('cmNoteStatus');
        const notePlan = planFields(byId('cmNotePlan'), config);
        if (notesOff) {
            // Mês fechado: a justificativa e a ação ficam só para leitura.
            notePlan.lock();
            noteText.readOnly = true;
            byId('cmNoteSave').hidden = true;
        }
        if (branch) {
            // Visão de uma filial: a justificativa e a ação do mês são escritas no total da empresa.
            const form = byId('cmNoteForm');
            form.hidden = true;
            const info = h('p', 'cm-branch-note', null, form.parentNode);
            info.dataset.branch = branch.code;
            h('i', 'cm-branch-dot', null, info).setAttribute('aria-hidden', 'true');
            h('span', null, `Filial ${branch.name}: a justificativa e a ação do mês são escritas no total da empresa. Escolha "Todas" no filtro de filial para ler ou escrever.`, info);
        }
        const actionLink = byId('cmActionLink');
        const actionByNumber = (number) => (number ? actions.find((item) => item.number === number) || null : null);
        const upsertAction = (action) => {
            const index = actions.findIndex((item) => item.number === action.number);
            if (index >= 0) actions[index] = action;
            else actions.unshift(action);
        };
        function showLinkedAction() {
            const action = actionByNumber(detail.note.action);
            notePlan.fill(action);
            actionLink.hidden = !action;
            if (action) actionLink.href = `${config.actions_url}#acao=${action.number}`;
        }

        function drawSheetTiles() {
            const node = byId('cmSheetTiles');
            node.replaceChildren();
            const tone = { abaixo: 'bad', atencao: 'warn', no_alvo: 'good' }[detail.status] || null;
            tile(node, {
                label: `Real · ${monthTag}`, help: 'real_mes', value: show(detail.unit, detail.real), title: show(detail.unit, detail.real, true), accent: '--cm-year-0', tone,
                foot: finite(detail.goal) && finite(detail.real) ? `R/M ${signedPct(detail.rm)} · ${detail.status_label}` : detail.status_label,
                drill: () => D.fetchJSON(detailUrl(detail.key, false)), canDrill: () => finite(detail.real),
            });
            const origin = (detail.goal_origin || [])[month - 1];
            const goalSource = origin === 'manual' ? 'digitada (botão Preencher ou "Metas e dados")'
                : origin === 'orcamento' ? (branch ? `orçamento do ano de ${branch.name} (Metas de Vendas)` : 'orçamento do ano (Metas de Vendas)')
                : origin === 'calculada' ? (detail.key === 'ticket' ? 'meta de faturamento ÷ meta de pedidos' : 'meta de faturamento ÷ meta de peso')
                    : detail.key === 'ticket' ? 'sem meta de pedidos (o ticket sai dela)' : detail.key === 'preco' ? 'sem meta de faturamento ou de peso'
                        : branch ? 'sem meta na filial (a digitada vale só para o total)'
                            : canEdit ? 'não existe no ERP: preencher' : 'não existe no ERP (só leitura para você)';
            const goalCard = tile(node, {
                label: `Meta · ${monthTag}`, help: 'meta_mes', value: finite(detail.goal) ? show(detail.unit, detail.goal) : 'sem meta', title: show(detail.unit, detail.goal, true), accent: '--cm-goal',
                foot: goalSource, actions: detail.manual_goal || detail.key === 'ticket' ? () => [{ label: 'Abrir Metas e dados', href: config.goals_url }] : null,
            });
            const target = goalTarget(detail);
            if (target) {
                const what = target === detail.key ? 'meta' : `meta de ${byKey[target].tab.toLowerCase()}`;
                fillButton(goalCard, `${finite(detail.goal) && !missingGoal(target) ? 'Editar' : 'Preencher'} ${what}`, () => openGoal(target, month), { className: 'cm-tile-fill' });
            }
            tile(node, {
                label: `vs ${SHORT[month - 1]}/${String(year - 1).slice(2)}`, help: 'vs_ano', value: signedPct(detail.vs_previous), accent: '--cm-year-1', tone: good(detail, detail.vs_previous),
                foot: `${year - 1}: ${show(detail.unit, detail.previous)} · ${year - 2}: ${show(detail.unit, detail.series.previous2[month - 1])}`,
                drill: () => D.fetchJSON(detailUrl(detail.key, false, year - 1, month)), canDrill: () => finite(detail.previous),
            });
            tile(node, {
                label: `Acumulado jan a ${SHORT[month - 1].toLowerCase()}`, help: 'real_acum', value: show(detail.unit, detail.acc_real), title: show(detail.unit, detail.acc_real, true), accent: '--mx-cat-3',
                tone: good(detail, detail.acc_rm), foot: `R/M ${signedPct(detail.acc_rm)} · vs ${year - 1} ${signedPct(detail.acc_vs_previous)}`,
                drill: () => D.fetchJSON(detailUrl(detail.key, true)), canDrill: () => finite(detail.acc_real),
            });
            if (detail.order) {
                const order = detail.order;
                tile(node, {
                    label: `${ORDER_LABEL[detail.key]} · ${monthTag}`, help: 'pedido', value: show(detail.unit, order.real), title: orderTitle(detail, order.real, detail.real), accent: '--cm-order',
                    foot: `faturado × pedido ${signedPct(vsOrder(detail.real, order.real))} · acumulado ${show(detail.unit, order.acc_real)} (${signedPct(vsOrder(detail.acc_real, order.acc_real))})`,
                    drill: () => D.fetchJSON(detailUrl(detail.key, false)), canDrill: () => finite(order.real),
                });
            }
        }
        function drawLegend() {
            const legend = byId('cmDetailLegend');
            legend.replaceChildren();
            YEARS.forEach(([_key, label, color]) => {
                const item = h('span', null, null, legend);
                h('i', null, null, item).style.background = `var(${color})`;
                item.appendChild(document.createTextNode(`Real ${label}`));
            });
            if (detail.order) {
                const item = h('span', null, null, legend);
                h('i', 'is-line cm-order-swatch', null, item);
                item.appendChild(document.createTextNode(`${ORDER_LABEL[detail.key]} ${year}`));
                item.appendChild(helpButton('pedido', ORDER_LABEL[detail.key]));
            }
            if (detail.series.goal.some(finite)) {
                const item = h('span', null, null, legend);
                h('i', 'is-line cm-goal-swatch', null, item);
                item.appendChild(document.createTextNode(`Meta ${year}`));
            } else {
                const note = h('span', 'cm-legend-note', `sem meta em ${year}`, legend);
                const target = goalTarget(detail);
                if (target) fillButton(note, 'preencher', () => openGoal(target, month), { className: 'cm-legend-fill' });
            }
        }
        function drawSeries() {
            const series = detail.series;
            const tableColumns = [{ label: '' }, ...SHORT.map((label, index) => ({ label, num: true, className: index + 1 === month ? 'cm-month' : '' })), { label: `Acum. até ${SHORT[month - 1]}`, num: true, className: 'cm-acc', help: 'acum_col' }];
            const ratio = (top, bottom) => top.map((value, index) => (finite(value) && finite(bottom[index]) && bottom[index] ? value / bottom[index] - 1 : null));
            const accBefore = accumulate(detail.key, 'previous', month);
            const accBefore2 = accumulate(detail.key, 'previous2', month);
            const lines = [
                [`Real ${year}`, series.real, accumulate(detail.key, 'real', month), 'value'],
                [`Real ${year - 1}`, series.previous, accBefore, 'value'],
                [`Real ${year - 2}`, series.previous2, accBefore2, 'value'],
                [`Meta ${year}`, series.goal, accumulate(detail.key, 'goal', month), 'value'],
                ['R/M', ratio(series.real, series.goal), detail.acc_rm, 'pct', 'serie_rm'],
                [`${String(year).slice(2)} × ${String(year - 1).slice(2)}`, ratio(series.real, series.previous), detail.acc_vs_previous, 'pct', 'serie_yy'],
                [`${String(year - 1).slice(2)} × ${String(year - 2).slice(2)}`, ratio(series.previous, series.previous2), finite(accBefore) && accBefore2 ? accBefore / accBefore2 - 1 : null, 'pct', 'serie_prev'],
            ];
            if (detail.order) {
                // O pedido das notas, logo abaixo do real de cada ano, e o faturado contra ele.
                const order = detail.order;
                const accRealNow = accumulate(detail.key, 'real', month);
                lines.splice(1, 0, [`${ORDER_LABEL[detail.key]} ${year}`, order.series.real, order.acc_real, 'order', 'pedido']);
                lines.splice(3, 0, [`${ORDER_LABEL[detail.key]} ${year - 1}`, order.series.previous, order.acc_previous, 'order', 'pedido']);
                lines.push(['Faturado × pedido', ratio(series.real, order.series.real), finite(accRealNow) && order.acc_real ? accRealNow / order.acc_real - 1 : null, 'pct-neutral', 'serie_pedido']);
            }
            // "pct-neutral" (faturado × pedido): sem verde ou vermelho, não é meta. "order": o pedido, mais discreto.
            const isPct = (kind) => kind === 'pct' || kind === 'pct-neutral';
            drawTable(detailTable, tableColumns, lines.map(([label, values, acc, kind, help]) => ({
                className: isPct(kind) ? 'cm-pct-row' : kind === 'order' ? 'cm-order-row' : '',
                cells: [{ content: label, className: 'cm-row-label', help },
                    ...values.map((value, index) => ({
                        content: isPct(kind) ? signedPct(value) : show(detail.unit, value),
                        className: [index + 1 === month ? 'cm-month' : '', kind === 'pct' ? toneClass(detail, value) : ''].filter(Boolean).join(' '),
                    })),
                    { content: isPct(kind) ? signedPct(acc) : show(detail.unit, acc), className: kind === 'pct' ? toneClass(detail, acc) : kind === 'pct-neutral' ? '' : 'cm-strong' }],
            })), { className: 'cm-series' });
        }
        function drawFacts() {
            facts.replaceChildren();
            const statusText = ['no_alvo', 'atencao', 'abaixo'].includes(detail.status)
                ? `${detail.status_label} (tolerância "Atenção": ${tolerance}${detail.dir === 'down' ? ', quanto menor, melhor' : ''})` : detail.status_label;
            const goalText = branch
                ? (detail.typed_goal ? `Sem meta na filial ${branch.name}: a meta digitada vale só para o total da empresa`
                    : detail.key === 'ticket' ? 'Sem meta na filial: o ticket sai da meta de pedidos, que é digitada e vale só para o total da empresa'
                        : detail.key === 'preco' ? `Calculada das metas de faturamento e peso do orçamento de ${branch.name}`
                            : `Orçamento do ano só de ${branch.name}: Metas de Vendas (USU_TORCMET) ou o orçamento do PBIX dessa unidade; a meta digitada vale só para o total`)
                : detail.typed_goal ? 'Digitada no botão "Preencher" ou em "Metas e dados" (não existe no ERP nem na planilha)'
                    : detail.key === 'ticket' || detail.key === 'preco' ? 'Calculada das metas de faturamento, pedidos e peso'
                        : 'Orçamento do ano: Metas de Vendas (USU_TORCMET) ou o orçamento do PBIX; nos meses sem ele, a digitada no botão "Preencher"';
            [['Definição', detail.definition], ['Fonte', branch ? `${detail.source.replace(/\.\s*$/, '')} · só a filial ${branch.name} (unidade do orçamento)` : detail.source], ['Status', statusText],
                ['Meta', goalText], ...(detail.order ? [[ORDER_LABEL[detail.key], ORDER_RULE.join(' ')]] : [])]
                .forEach(([term, value]) => { const item = h('div', null, null, facts); h('dt', null, term, item); h('dd', null, value, item); });
        }
        function select(key) {
            detail = byKey[key] || rows[0];
            selected = detail.key;
            helpContext.indicator = detail.key;
            helpContext.indicatorTab = detail.tab;
            renderIndicators();
            byId('cmDetailTitle').textContent = detail.label;
            byId('cmDetailSub').textContent = `${detail.definition} · ${data.month_label}`;
            const statusNode = byId('cmDetailStatus');
            statusNode.replaceChildren();
            badge(TONE[detail.status] || 'info', detail.status_label, statusNode);
            byId('cmChartTitle').textContent = `${detail.tab} · ${year - 2}, ${year - 1} e ${year} contra a meta`;
            const position = keys.indexOf(detail.key);
            byId('cmPrevSheet').title = `Anterior: ${byKey[keys[(position + keys.length - 1) % keys.length]].tab}`;
            byId('cmNextSheet').title = `Próximo: ${byKey[keys[(position + 1) % keys.length]].tab}`;
            drawSheetTiles();
            chart.update({
                label: `${detail.label}: real de ${year - 2}, ${year - 1} e ${year} e a meta de ${year}, mês a mês`,
                labels: SHORT.slice(), highlight: month - 1, goal: detail.series.goal.map((value) => (finite(value) ? value : null)),
                series: YEARS.map(([seriesKey, label, _color, className]) => ({ name: `Real ${label}`, values: detail.series[seriesKey], className })),
                lines: detail.order ? [{ name: `${ORDER_LABEL[detail.key]} ${year}`, values: detail.order.series.real.map((value) => (finite(value) ? value : null)), className: 'cm-order' }] : [],
            });
            drawLegend();
            drawSeries();
            drawFacts();
            noteText.value = detail.note.text || '';
            showLinkedAction();
            byId('cmNoteTitle').textContent = `Justificativa e ação · ${detail.tab} · ${monthTag}`;
            const required = !!detail.note_required && !notesOff;
            const requiredNode = byId('cmNoteRequired');
            requiredNode.textContent = branch ? 'total da empresa' : monthClosed ? 'mês fechado' : required ? 'obrigatória' : 'opcional';
            requiredNode.className = `cm-required${required ? ' is-required' : ''}`;
            noteText.placeholder = required ? 'Ex.: queda de 12% em bobina mono por parada de 9 dias na extrusora 3; carteira de 180 t para o próximo mês.'
                : detail.status === 'no_alvo' ? 'Opcional: o que explica o bom resultado. Ex.: alta de 18% puxada por bobina laminada (+R$ 1,5 mi) e 27 clientes a mais que no ano anterior.'
                    : 'Opcional: um comentário sobre o indicador no mês.';
            let hint = '';
            if (required) {
                hint = detail.status === 'abaixo' ? 'Abaixo da meta: a justificativa é obrigatória; registre também a ação logo abaixo.'
                    : 'Em atenção (abaixo da meta, dentro da tolerância): a justificativa é obrigatória.';
            }
            setStatus(noteStatus, detail.note.by ? `Última edição: ${detail.note.by}, ${detail.note.at}` : hint, detail.note.by ? null : (required ? 'warn' : null));
            if (monthClosed) {
                if (!detail.note.text) noteText.placeholder = 'Sem justificativa no mês.';
                setStatus(noteStatus, `${closedLabel(closedInfo)}: só leitura.${detail.note.by ? ` Última edição: ${detail.note.by}, ${detail.note.at}.` : ''}`);
            }
            renderComposition();
        }
        const step = (delta) => openSheet(keys[(keys.indexOf(detail.key) + delta + keys.length) % keys.length]);
        byId('cmPrevSheet').addEventListener('click', () => step(-1));
        byId('cmNextSheet').addEventListener('click', () => step(1));
        D.attach(detailTable, {
            name: 'Tabela do indicador',
            label: () => '',
            table: () => {
                const series = detail.series;
                return {
                    columns: [{ key: 'month', label: 'Mês' }, { key: 'real', label: `Real ${year}`, type: VALUE_TYPE[detail.unit] || 'dec' },
                        { key: 'previous', label: `Real ${year - 1}`, type: VALUE_TYPE[detail.unit] || 'dec' }, { key: 'previous2', label: `Real ${year - 2}`, type: VALUE_TYPE[detail.unit] || 'dec' },
                        { key: 'goal', label: `Meta ${year}`, type: VALUE_TYPE[detail.unit] || 'dec' }],
                    rows: SHORT.map((label, index) => ({ month: label, real: series.real[index], previous: series.previous[index], previous2: series.previous2[index], goal: series.goal[index] })),
                };
            },
        });
        byId('cmNoteForm').addEventListener('submit', async (event) => {
            event.preventDefault();
            if (branch) { setStatus(noteStatus, 'Na visão de uma filial não se escreve justificativa: escolha "Todas".', 'bad'); return; }
            if (monthClosed) { setStatus(noteStatus, `${closedLabel(closedInfo)}: não aceita mais alterações.`, 'bad'); return; }
            if (detail.note_required && !noteText.value.trim()) {
                setStatus(noteStatus, 'A justificativa é obrigatória: o indicador está abaixo da meta. Escreva o fato e o número.', 'bad');
                noteText.focus();
                return;
            }
            const plan = notePlan.read();
            const problem = notePlan.check(plan);
            if (problem) { setStatus(noteStatus, problem, 'bad'); return; }
            const button = byId('cmNoteSave');
            button.disabled = true;
            setStatus(noteStatus, 'Salvando…');
            try {
                const result = await postJSON(config.note_url, { ano: year, mes: month, indicador: detail.key, texto: noteText.value, ...(plan ? { plano: plan } : {}) });
                detail.note = { text: result.note.text, action: result.note.action, by: result.note.by, at: result.note.at };
                if (result.action) upsertAction(result.action);
                showLinkedAction();
                renderIndicators();
                renderStatusTiles();
                const tab = byId(`cmTab-${detail.key}`);
                const mark = tab && tab.querySelector('.cm-tab-alert');
                if (mark && detail.note.text) mark.remove();
                setStatus(noteStatus, `Salvo: ${result.note.by}, ${result.note.at}`, 'good');
            } catch (error) {
                setStatus(noteStatus, error.message, 'bad');
            } finally {
                button.disabled = false;
            }
        });

        // ---- o que explica o mês: a composição contra o mesmo mês do ano anterior (carregada uma vez, na 1ª aba aberta)
        const compositionNode = byId('cmComposition');
        const dimsNode = byId('cmCompositionDims');
        const compositionNote = byId('cmCompositionNote');
        const COMPOSITION_NOTE = {
            positivacao: 'o grupo que compra de várias famílias, representantes ou unidades conta em cada um',
            novos: 'cada grupo conta onde fez a primeira compra',
            reativacao: 'cada grupo conta onde comprou na volta',
            perdidos: 'cada grupo conta onde comprou pela última vez (3 meses antes)',
        };
        const compositionChosen = {};
        // Positivação por cliente: quem comprou só agora (ganho), só no ano anterior (perdido) ou nos dois (manteve).
        const BUYER_SITUATION = {
            perdido: { label: 'Perdido', tone: 'bad', filter: 'Perdidos' },
            ganho: { label: 'Ganho', tone: 'good', filter: 'Ganhos' },
            manteve: { label: 'Manteve', tone: 'info', filter: 'Mantiveram' },
        };
        let buyerFilter = 'todos';
        // Justificativa e ação de cada agrupamento (família, representante, unidade ou cliente) do mês.
        const groupNotes = new Map((data.group_notes || []).map((note) => [`${note.indicator}|${note.dimension}|${note.item}`, note]));
        const groupNote = (dimKey, row) => groupNotes.get(`${detail.key}|${dimKey}|${row.key}`) || null;
        function openGroupNote(dim, row) {
            const note = groupNote(dim.key, row) || {};
            const delta = finite(row.delta) ? `${row.delta > 0 ? '+' : ''}${show(detail.unit, row.delta)}` : '–';
            const kind = dim.label.replace('Por ', '').replace(/^./, (letter) => letter.toUpperCase());
            noteDialog.open({
                choices: config,
                title: `${detail.tab} · ${row.label}`,
                sub: `${kind} · ${composition.label}: ${show(detail.unit, row.now)} contra ${show(detail.unit, row.before)} em ${composition.previous_label} (${delta})`,
                text: note.text || '', by: note.by, at: note.at, action: actionByNumber(note.action),
                placeholder: `O que explica ${row.label} no mês (fato e número).`,
                url: config.note_url,
                payload: { ano: year, mes: month, indicador: detail.key, dimensao: dim.key, item: row.key, item_label: row.label },
                saved: (result) => {
                    groupNotes.set(`${detail.key}|${dim.key}|${row.key}`, result.note);
                    if (result.action) upsertAction(result.action);
                    renderComposition();
                },
            });
        }
        function groupNoteCell(dim, row) {
            const note = groupNote(dim.key, row);
            const filled = !!(note && (note.text || note.action));
            const node = document.createElement('span');
            node.className = 'cm-group-note';
            if (filled && note.text) h('span', 'cm-note-cell', note.text, node).title = `${note.text}${note.by ? ` (${note.by}, ${note.at})` : ''}`;
            if (filled && note.action) {
                const action = actionByNumber(note.action);
                badge(action && action.overdue ? 'bad' : 'info', `ação nº ${note.action}`, node).title = action
                    ? `${action.description} · ${action.responsible} · prazo ${dateText(action.deadline)} · ${action.status_label}` : '';
            }
            if (notesOff) {
                if (!filled) node.textContent = '—';
                return node;
            }
            const button = h('button', 'cm-note-btn', filled ? 'editar' : '+ justificar', node);
            button.type = 'button';
            button.title = `Justificativa e ação: ${row.label}`;
            button.addEventListener('click', (event) => { event.stopPropagation(); openGroupNote(dim, row); });
            return node;
        }
        let composition = null;
        let compositionLoad = null;
        let compositionView = null;
        function loadComposition() {
            if (!compositionLoad) {
                compositionLoad = fetch(`${config.detail_url}?composicao=1&ano=${year}&mes=${month}${branchQuery}`, { credentials: 'same-origin', headers: { Accept: 'application/json' } })
                    .then((response) => response.json().catch(() => ({})).then((body) => {
                        if (!response.ok || body.error) throw new Error(body.error || `O servidor respondeu ${response.status}.`);
                        return body;
                    }))
                    .catch((error) => { compositionLoad = null; throw error; });
            }
            return compositionLoad;
        }
        function renderComposition() {
            byId('cmCompositionTitle').textContent = `O que explica ${detail.tab.toLowerCase()} em ${monthTag}`;
            if (!composition) {
                dimsNode.replaceChildren();
                compositionNode.replaceChildren();
                compositionView = null;
                setStatus(compositionNote, 'Carregando a composição do mês…');
                loadComposition().then((result) => { composition = result; renderComposition(); }).catch((error) => setStatus(compositionNote, error.message, 'bad'));
                return;
            }
            const item = composition.indicators[detail.key];
            const dims = item ? item.dims : [];
            const chosen = dims.find((dim) => dim.key === compositionChosen[detail.key]) || dims[0];
            if (!chosen) { compositionNode.replaceChildren(); setStatus(compositionNote, 'Sem composição para este indicador.'); return; }
            compositionChosen[detail.key] = chosen.key;
            byId('cmCompositionSub').textContent = `${composition.label} contra ${composition.previous_label}, por ${dims.map((dim) => dim.label.replace('Por ', '')).join(', ')}${COMPOSITION_NOTE[detail.key] ? ` · ${COMPOSITION_NOTE[detail.key]}` : ''}`;
            dimsNode.replaceChildren();
            dims.forEach((dim) => {
                const button = h('button', dim.key === chosen.key ? 'is-active' : null, dim.label.replace('Por ', '').replace(/^./, (letter) => letter.toUpperCase()), dimsNode);
                button.type = 'button';
                button.setAttribute('aria-pressed', dim.key === chosen.key ? 'true' : 'false');
                button.addEventListener('click', () => { compositionChosen[detail.key] = dim.key; renderComposition(); });
            });
            const filterNode = byId('cmCompositionFilter');
            if (chosen.summary) { renderBuyers(item, chosen); return; }
            if (filterNode) filterNode.remove();
            const unit = detail.unit;
            const share = chosen.rows.some((row) => finite(row.share));
            const volume = item.volume;
            const name = chosen.label.replace('Por ', '').replace(/^./, (letter) => letter.toUpperCase());
            // Faturamento e peso: o pedido das notas do item no mês, logo depois do faturado.
            const order = !!item.order;
            const tableColumns = [{ label: name }, { label: composition.label, num: true, help: 'comp_now' },
                ...(order ? [{ label: `${ORDER_LABEL[detail.key]} ${composition.label}`, num: true, help: 'comp_order' }] : []),
                { label: composition.previous_label, num: true, help: 'comp_before' },
                { label: 'Diferença', num: true, help: 'comp_diff' }, { label: 'Variação', num: true, help: 'comp_var' }];
            if (share) tableColumns.push({ label: 'Part.', num: true, help: 'comp_share' });
            if (volume) tableColumns.push({ label: volume === 'kg' ? `Peso ${composition.label}` : `Pedidos ${composition.label}`, num: true, help: 'comp_volume' });
            tableColumns.push({ label: 'Justificativa e ação' });
            compositionView = { chosen, unit, share, volume, name, order, rows: chosen.rows };
            const total = item.total;
            const totalDelta = finite(total.now) && finite(total.before) ? total.now - total.before : null;
            drawTable(compositionNode, tableColumns, chosen.rows.map((row, index) => {
                let label = row.label;
                if (row.href) { label = document.createElement('a'); label.href = row.href; label.textContent = row.label; }
                const cells = [
                    { content: label, sub: row.sub || null, className: 'cm-wrap' },
                    { content: show(unit, row.now), title: show(unit, row.now, true), className: 'cm-strong' },
                    ...(order ? [{ content: show(unit, row.order_now), title: `${show(unit, row.order_now, true)} · faturado × pedido ${signedPct(vsOrder(row.now, row.order_now))}`, className: 'cm-order-cell' }] : []),
                    { content: show(unit, row.before), title: show(unit, row.before, true) },
                    { content: signed(unit, row.delta), className: toneClass(detail, row.delta) },
                    { content: signedPct(row.change), className: toneClass(detail, row.change) },
                ];
                if (share) cells.push(pct(row.share));
                if (volume) cells.push(volume === 'kg' ? tons(row.volume) : N0.format(row.volume || 0));
                cells.push({ content: groupNoteCell(chosen, row), className: 'cm-wrap' });
                return { index, cells };
            }), {
                className: 'cm-composition', empty: 'Nada neste mês nem no mesmo mês do ano anterior.',
                footer: [`Total ${detail.tab.toLowerCase()}`, show(unit, total.now), ...(order ? [show(unit, total.order_now)] : []), show(unit, total.before), signed(unit, totalDelta),
                    signedPct(finite(total.now) && total.before ? total.now / total.before - 1 : null),
                    ...(share ? ['100%'] : []), ...(volume ? [''] : []), ''],
            });
            setStatus(compositionNote, chosen.limited ? `Os ${chosen.rows.length} clientes que mais mudaram, de ${N0.format(chosen.count)}` : `${N0.format(chosen.count)} ${chosen.count === 1 ? 'item' : 'itens'}`);
        }
        // Positivação aberta por cliente: o faturamento de quem entrou, saiu ou manteve; ganhos − perdidos = a diferença do mês.
        function renderBuyers(item, chosen) {
            let filterNode = byId('cmCompositionFilter');
            if (!filterNode) {
                filterNode = h('div', 'mx-segment-toggle cm-buyer-filter', null, null);
                filterNode.id = 'cmCompositionFilter';
                filterNode.setAttribute('role', 'group');
                filterNode.setAttribute('aria-label', 'Mostrar clientes');
                dimsNode.after(filterNode);
            }
            const counts = chosen.summary;
            filterNode.replaceChildren();
            [['todos', `Todos (${N0.format(chosen.count)})`], ...Object.entries(BUYER_SITUATION).map(([key, spec]) => [key, `${spec.filter} (${N0.format(counts[key] || 0)})`])].forEach(([key, text]) => {
                const button = h('button', key === buyerFilter ? 'is-active' : null, text, filterNode);
                button.type = 'button';
                button.setAttribute('aria-pressed', key === buyerFilter ? 'true' : 'false');
                button.addEventListener('click', () => { buyerFilter = key; renderComposition(); });
            });
            const rows = chosen.rows.filter((row) => buyerFilter === 'todos' || row.situation === buyerFilter);
            const tableColumns = [{ label: 'Cliente' }, { label: 'Situação', help: 'buyer_situation' }, { label: `Faturamento ${composition.label}`, num: true, help: 'buyer_value' },
                { label: `Valor do pedido ${composition.label}`, num: true, help: 'comp_order' },
                { label: `Faturamento ${composition.previous_label}`, num: true, help: 'buyer_value' }, { label: 'Diferença', num: true, help: 'comp_diff' },
                { label: 'Variação', num: true, help: 'comp_var' },
                { label: 'Justificativa e ação' }];
            compositionView = { buyers: true, rows, chosen };
            const sum = (key) => rows.reduce((acc, row) => acc + (row[key] || 0), 0);
            const totalNow = sum('value_now');
            const totalBefore = sum('value_before');
            drawTable(compositionNode, tableColumns, rows.map((row, index) => {
                let label = row.label;
                if (row.href) { label = document.createElement('a'); label.href = row.href; label.textContent = row.label; }
                const spec = BUYER_SITUATION[row.situation];
                const badgeNode = document.createElement('span');
                badge(spec.tone, spec.label, badgeNode).title = row.situation === 'ganho' ? `Comprou em ${composition.label} e não em ${composition.previous_label}`
                    : row.situation === 'perdido' ? `Comprou em ${composition.previous_label} e não em ${composition.label}` : 'Comprou nos dois meses';
                const delta = (row.value_now || 0) - (row.value_before || 0);
                return {
                    index,
                    cells: [
                        { content: label, sub: row.sub || null, className: 'cm-wrap' }, { content: badgeNode },
                        { content: row.value_now ? money(row.value_now) : '–', title: moneyFull(row.value_now), className: 'cm-strong' },
                        { content: row.order_value_now ? money(row.order_value_now) : '–', title: moneyFull(row.order_value_now), className: 'cm-order-cell' },
                        { content: row.value_before ? money(row.value_before) : '–', title: moneyFull(row.value_before) },
                        { content: `${delta > 0 ? '+' : ''}${money(delta)}`, className: delta > 0 ? 'cm-good' : delta < 0 ? 'cm-bad' : '' },
                        { content: signedPct(row.value_before ? row.value_now / row.value_before - 1 : null), className: row.value_before ? (row.value_now >= row.value_before ? 'cm-good' : 'cm-bad') : '' },
                        { content: groupNoteCell(chosen, row), className: 'cm-wrap' },
                    ],
                };
            }), {
                className: 'cm-composition', empty: 'Nenhum cliente nesta situação.',
                footer: [`Total (${N0.format(rows.length)} ${rows.length === 1 ? 'cliente' : 'clientes'})`, '', money(totalNow), money(sum('order_value_now')), money(totalBefore),
                    `${totalNow - totalBefore > 0 ? '+' : ''}${money(totalNow - totalBefore)}`, signedPct(totalBefore ? totalNow / totalBefore - 1 : null), ''],
            });
            const total = item.total;
            const diff = finite(total.now) && finite(total.before) ? total.now - total.before : null;
            setStatus(compositionNote, `${N0.format(counts.ganho || 0)} ganhos − ${N0.format(counts.perdido || 0)} perdidos = ${diff > 0 ? '+' : ''}${N0.format(diff || 0)} clientes `
                + `(de ${N0.format(total.before || 0)} para ${N0.format(total.now || 0)}) · ${N0.format(counts.manteve || 0)} mantiveram${chosen.limited ? ` · mostrando ${chosen.rows.length} de ${N0.format(chosen.count)}` : ''}`);
        }
        D.attach(compositionNode, {
            name: 'O que explica o mês',
            label: (index) => (compositionView && compositionView.rows[index] ? compositionView.rows[index].label : ''),
            table: () => {
                if (!compositionView) return { columns: [], rows: [] };
                if (compositionView.buyers) {
                    return {
                        columns: [{ key: 'label', label: 'Cliente', sub: 'sub', href: 'href' }, { key: 'situation_label', label: 'Situação' },
                            { key: 'value_now', label: `Faturamento ${composition.label}`, type: 'money', total: true, strong: true },
                            { key: 'order_value_now', label: `Valor do pedido ${composition.label}`, type: 'money', total: true },
                            { key: 'value_before', label: `Faturamento ${composition.previous_label}`, type: 'money', total: true },
                            { key: 'delta_value', label: 'Diferença', type: 'money', total: true }, { key: 'note', label: 'Justificativa', wrap: true }],
                        rows: compositionView.rows.map((row, index) => ({
                            ...row, situation_label: BUYER_SITUATION[row.situation].label, delta_value: (row.value_now || 0) - (row.value_before || 0), __index: index,
                            note: (groupNote(compositionView.chosen.key, row) || {}).text || '',
                        })),
                    };
                }
                const { unit, share, volume, name, order } = compositionView;
                const type = VALUE_TYPE[unit] || 'dec';
                const columns = [{ key: 'label', label: name, sub: 'sub', href: 'href' }, { key: 'now', label: composition.label, type, total: share, strong: true },
                    ...(order ? [{ key: 'order_now', label: `${ORDER_LABEL[detail.key]} ${composition.label}`, type, total: share }] : []),
                    { key: 'before', label: composition.previous_label, type, total: share }, { key: 'delta', label: 'Diferença', type, total: share },
                    { key: 'change', label: 'Variação', type: 'pct', digits: 1 }];
                if (share) columns.push({ key: 'share', label: 'Participação', type: 'pct', digits: 1 });
                if (volume) columns.push({ key: 'volume', label: volume === 'kg' ? 'Peso' : 'Pedidos', type: volume === 'kg' ? 'kg' : 'int', total: true });
                columns.push({ key: 'note', label: 'Justificativa', wrap: true });
                return { columns, rows: compositionView.rows.map((row, index) => ({ ...row, __index: index, note: (groupNote(compositionView.chosen.key, row) || {}).text || '' })) };
            },
            drill: (index) => D.fetchJSON(`${config.detail_url}?grupo=${encodeURIComponent(compositionView.rows[index].root)}&ano=${year}&mes=${month}${branchQuery}`),
            canDrill: (index) => !!(compositionView && compositionView.rows[index] && compositionView.rows[index].root),
            actions: (index) => {
                const row = compositionView && compositionView.rows[index];
                return row && row.href ? [{ label: 'Abrir a ficha do cliente', href: row.href }] : [];
            },
        });

        // ---- Dados: a aba "Dados" da planilha (real do ERP, metas e calculados), desenhada na 1ª vez que abre
        const SERIES = [['real', `Real ${year}`, 0], ['previous', `Real ${year - 1}`, 1], ['previous2', `Real ${year - 2}`, 2], ['goal', `Meta ${year}`, null]];
        // Faturamento e peso: o pedido das notas dos 3 anos, embaixo das séries do indicador ("order:<série>").
        const ORDER_SERIES = (row) => [['order:real', `${ORDER_LABEL[row.key]} ${year}`, 0], ['order:previous', `${ORDER_LABEL[row.key]} ${year - 1}`, 1],
            ['order:previous2', `${ORDER_LABEL[row.key]} ${year - 2}`, 2]];
        const CALCULATED = new Set(['ticket', 'preco']);
        const dataLines = [];
        let dataDrawn = false;
        function renderData() {
            if (dataDrawn) return;
            dataDrawn = true;
            const node = byId('cmDataGrid');
            node.replaceChildren();
            const grid = h('table', 'mx-table mx-table-compact cm-table cm-data', null, node);
            const head = h('tr', null, null, h('thead', null, null, grid));
            h('th', null, 'Indicador', head);
            h('th', null, 'Série', head);
            SHORT.forEach((label, index) => h('th', `is-num${index + 1 === month ? ' cm-month' : ''}`, label, head));
            h('th', 'is-num cm-acc', `Acum. até ${SHORT[month - 1]}`, head).appendChild(helpButton('dados_acum', 'acumulado'));
            rows.forEach((row, group) => {
                const body = h('tbody', group % 2 ? 'cm-data-odd' : null, null, grid);
                const seriesList = row.order ? [...SERIES, ...ORDER_SERIES(row)] : SERIES;
                seriesList.forEach(([series, label, offset], position) => {
                    const isOrder = series.startsWith('order:');
                    const tr = h('tr', series === 'goal' ? 'cm-data-goal' : isOrder ? 'cm-data-order' : null, null, body);
                    if (!position) {
                        const th = h('th', 'cm-data-group', null, tr);
                        th.rowSpan = seriesList.length;
                        th.scope = 'rowgroup';
                        const open = h('button', 'cm-data-open', row.label, th);
                        if (CALCULATED.has(row.key)) th.appendChild(helpButton(row.key === 'ticket' ? 'dados_ticket' : 'dados_preco', row.label));
                        open.type = 'button';
                        open.title = `Abrir a aba ${row.tab}`;
                        open.addEventListener('click', () => openSheet(row.key, { scroll: true }));
                        const origin = row.typed_goal ? (branch ? 'sem meta na filial' : 'meta digitada') : CALCULATED.has(row.key) ? 'calculado' : 'meta do orçamento';
                        h('span', 'mx-cell-sub', `${row.dir === 'down' ? 'quanto menor, melhor · ' : ''}${origin}`, th);
                    }
                    const seriesCell = h('td', 'cm-data-series', label, tr);
                    if (series === 'order:real') seriesCell.appendChild(helpButton('pedido', label));
                    const target = series === 'goal' ? goalTarget(row) : null;
                    if (target) {
                        const pending = missingGoal(target);
                        fillButton(seriesCell, pending ? 'preencher' : 'editar', () => openGoal(target, month), {
                            quiet: !pending, title: `${pending ? 'Preencher' : 'Editar'} a meta de ${byKey[target].tab.toLowerCase()}${target === row.key ? '' : ` (${row.tab.toLowerCase()} sai dela)`}`,
                        });
                    }
                    const values = isOrder ? row.order.series[series.slice(6)] : row.series[series];
                    const line = dataLines.length;
                    const acc = isOrder ? orderAcc(row, series.slice(6), month) : accumulate(row.key, series, month);
                    dataLines.push({ row, series, label, offset, values, acc });
                    values.forEach((value, index) => {
                        const frozen = closedMonths.has(index + 1) && (series === 'real' || series === 'goal');
                        // Na filial não há o que digitar: a meta digitada vale só para o total.
                        const missing = !branch && series === 'goal' && !finite(value) && !closedMonths.has(index + 1) && (row.typed_goal || (row.manual_goal && !locked(row.key, index)));
                        // Como a planilha: amarelo = falta, cinza = calculado, texto azul = dado digitado.
                        const typed = series === 'goal' && finite(value) && (row.goal_origin || [])[index] === 'manual';
                        const classes = ['is-num', index + 1 === month ? 'cm-month' : '', missing ? 'is-missing' : '', CALCULATED.has(row.key) ? 'is-calc' : '', typed ? 'is-typed' : ''].filter(Boolean).join(' ');
                        const td = h('td', classes, finite(value) ? show(row.unit, value) : '–', tr);
                        td.title = finite(value) ? `${row.tab} · ${label} · ${SHORT[index]}: ${show(row.unit, value, true)}` : (missing ? 'Falta a meta: digitar em "Metas e dados"' : '');
                        if (frozen) {
                            td.classList.add('is-closed');
                            td.title = `${td.title ? `${td.title} · ` : ''}mês fechado: valor do fechamento`;
                        }
                        td.setAttribute('data-mx-index', line * 13 + index);
                        if (missing && target) {
                            td.classList.add('is-fillable');
                            td.tabIndex = 0;
                            td.title = `Falta a meta de ${SHORT[index]}: clique para preencher`;
                            const openMonth = () => openGoal(target, index + 1);
                            td.addEventListener('click', openMonth);
                            td.addEventListener('keydown', (event) => { if (event.key === 'Enter') { event.preventDefault(); openMonth(); } });
                        }
                    });
                    const total = h('td', ['is-num cm-acc cm-strong', CALCULATED.has(row.key) ? 'is-calc' : ''].filter(Boolean).join(' '), finite(acc) ? show(row.unit, acc) : '–', tr);
                    total.title = finite(acc) ? `${row.tab} · ${label} · jan a ${SHORT[month - 1].toLowerCase()}: ${show(row.unit, acc, true)}` : '';
                    total.setAttribute('data-mx-index', line * 13 + 12);
                });
            });
        }
        D.attach(byId('cmDataGrid'), {
            name: 'Dados mensais dos indicadores',
            label: (index) => {
                const line = dataLines[Math.floor(index / 13)];
                const column = index % 13;
                return line ? `${line.row.tab} · ${line.label} · ${column === 12 ? `jan a ${SHORT[month - 1].toLowerCase()}` : SHORT[column]}` : '';
            },
            table: () => ({
                columns: [{ key: 'indicator', label: 'Indicador' }, { key: 'series', label: 'Série' }, ...SHORT.map((label, index) => ({ key: `m${index}`, label, type: 'dec', digits: 2 })),
                    { key: 'acc', label: `Acum. até ${SHORT[month - 1]}`, type: 'dec', digits: 2 }],
                rows: dataLines.map((line, index) => ({
                    indicator: line.row.label, series: line.label, acc: finite(line.acc) ? line.acc : null, __index: index * 13,
                    ...Object.fromEntries(line.values.map((value, position) => [`m${position}`, finite(value) ? value : null])),
                })),
            }),
            drill: (index) => {
                const line = dataLines[Math.floor(index / 13)];
                const column = index % 13;
                return D.fetchJSON(detailUrl(line.row.key, column === 12, year - line.offset, column === 12 ? month : column + 1));
            },
            canDrill: (index) => {
                const line = dataLines[Math.floor(index / 13)];
                const column = index % 13;
                return !!line && line.offset != null && finite(column === 12 ? line.acc : line.values[column]);
            },
        });

        // ---- mês corrente e pauta estratégica (parte de baixo do Painel)
        const current = data.current;
        const currentNode = byId('cmCurrent');
        if (current && currentNode) {
            const ratio = current.projection_ratio;
            tile(currentNode, {
                label: 'Projeção do mês corrente vs meta', help: 'projecao', value: money(current.projection_value), title: moneyFull(current.projection_value), accent: '--mx-chart-1',
                tone: finite(ratio) ? (ratio >= 1 ? 'good' : ratio >= 0.95 ? 'warn' : 'bad') : null,
                foot: `${finite(ratio) ? `${pct(ratio, 0)} da meta${current.goal_manual ? ' digitada' : ''} de ${money(current.goal_value)} · faturado ${money(current.billed_value)} + carteira do mês` : 'sem meta no mês'}`
                    + (finite(current.billed_order_value) ? ` · pedido das notas do mês ${money(current.billed_order_value)}` : ''),
                drill: () => ({
                    title: `Projeção de ${current.month_label}`, subtitle: `Faturado no mês + carteira com entrega no mês (atrasados entram no mês) · ${current.basis_label}`,
                    summary: [{ label: 'Projeção', value: moneyFull(current.projection_value), note: tons(current.projection_kg) }, { label: 'Meta', value: moneyFull(current.goal_value), note: tons(current.goal_kg) },
                        { label: 'Projeção ÷ meta', value: pct(ratio, 0), note: finite(current.pace) ? `ritmo do mês: ${pct(current.pace, 0)} dos dias úteis` : '' },
                        { label: 'Pedido das notas do mês', value: moneyFull(current.billed_order_value), note: `${tons(current.billed_order_kg)} · faturado × pedido ${signedPct(vsOrder(current.billed_value, current.billed_order_value))}` }],
                    sections: [{ key: 'composicao', label: 'Composição', columns: [{ key: 'part', label: 'Parte' }, { key: 'value', label: 'Valor', type: 'money', total: true }, { key: 'kg', label: 'Peso', type: 'kg', total: true },
                        { key: 'order_value', label: 'Valor do pedido', type: 'money' }, { key: 'order_kg', label: 'Peso do pedido', type: 'kg' }],
                        rows: [{ part: 'Faturado no mês', value: current.billed_value, kg: current.billed_kg, order_value: current.billed_order_value, order_kg: current.billed_order_kg },
                            { part: 'Carteira a faturar no mês', value: current.projection_value - current.billed_value, kg: current.projection_kg - current.billed_kg, order_value: null, order_kg: null }] }],
                }),
                actions: () => [{ label: 'Abrir no painel Orçamento', href: `/dashes/orcamento/#m=${new Date(`${data.today}T12:00:00`).getMonth() + 1}` }],
            });
            // Pedidos em risco: o valor da Revisão Semanal, se foi digitado; senão, os pedidos em atraso do ERP.
            const riskTyped = finite(current.risk_value);
            const risk = riskTyped ? current.risk_value : current.late_value;
            const riskCard = tile(currentNode, {
                label: riskTyped ? 'Pedidos em risco (Revisão Semanal)' : 'Pedidos em risco (atraso)', help: 'pedidos_risco', value: money(risk), title: moneyFull(risk), accent: '--mx-bad', tone: risk ? 'bad' : 'good',
                foot: riskTyped ? `${current.risk_note || 'valor digitado'} · em atraso no ERP: ${money(current.late_value)}`
                    : `${N0.format(current.late_orders)} pedido(s) com entrega vencida · ${tons(current.late_kg)} · ${branch ? `só ${branch.name}` : 'sem o valor da Revisão Semanal'}`,
                drill: () => ({ title: 'Pedidos em risco', subtitle: 'Itens em aberto com entrega vencida (a lista completa está no painel Orçamento, cartão "Pedidos em atraso")',
                    summary: [...(riskTyped ? [{ label: 'Revisão Semanal', value: moneyFull(current.risk_value), note: current.risk_note || 'valor digitado' }] : []),
                        { label: 'Em atraso no ERP', value: moneyFull(current.late_value) }, { label: 'Peso', value: tons(current.late_kg) }, { label: 'Pedidos', value: N0.format(current.late_orders) }], sections: [] }),
                actions: () => [{ label: 'Ver os pedidos no painel Orçamento', href: '/dashes/orcamento/' }],
            });
            if (canEdit) fillButton(riskCard, riskTyped ? 'Editar valor' : 'Informar valor', () => openWeekly('pedidos_risco'), { className: 'cm-tile-fill' });
            const opportunityCard = tile(currentNode, {
                label: 'Oportunidades abertas (ponderado)', help: 'oportunidades', value: branch ? 'só no total' : finite(current.opportunities) ? money(current.opportunities) : 'não informado', title: moneyFull(current.opportunities), accent: '--mx-cat-3',
                foot: branch ? 'a Revisão Semanal informa a empresa toda' : finite(current.opportunities) ? (current.opportunities_note || 'da Revisão Semanal') : 'sem fonte no ERP: preencher com o valor da Revisão Semanal',
                actions: () => [{ label: 'Ver em Metas e dados', href: config.goals_url || '/dashes/comite/metas/' }],
            });
            if (canEdit) fillButton(opportunityCard, finite(current.opportunities) ? 'Editar valor' : 'Preencher', () => openWeekly('oportunidades'), { className: 'cm-tile-fill' });
            tile(currentNode, {
                label: 'Decisões pedidas à Diretoria', help: 'decisoes', value: N0.format(data.counters.decisions_open), accent: '--mx-cat-4',
                foot: 'em aberto', drill: () => listResult('Decisões da Diretoria em aberto', 'Tipo "Decisão da Diretoria", ainda não concluídas', actionColumns,
                    actions.filter((item) => item.open && item.kind === 'decisao').map(actionRow)),
            });
            tile(currentNode, {
                label: 'Ações e decisões com prazo vencido', help: 'vencidas', value: N0.format(data.counters.overdue), accent: '--mx-bad', tone: data.counters.overdue ? 'bad' : 'good',
                foot: 'abertas com prazo antes de hoje', drill: () => listResult('Ações e decisões vencidas', 'Prazo antes de hoje e não concluídas', actionColumns,
                    actions.filter((item) => item.overdue).map(actionRow)),
            });
        }

        showFlash(strip);
        renderIndicators();
        openSheet(fromHash() || 'painel');
    }

    // ------------------------------------------------------------------ Ações e decisões
    function initActions() {
        let actions = read('cmActions') || [];
        const tableNode = byId('cmActionsTable');
        const form = byId('cmActionForm');
        const section = byId('cmActionFormSection');
        const status = byId('cmActionStatus');
        const search = byId('cmActionSearch');
        const fill = (select, items) => items.forEach((item) => { const option = h('option', null, item.label, select); option.value = item.value; });
        fill(form.elements.tipo, config.kinds);
        fill(form.elements.origem, config.origins);
        fill(form.elements.diretoria, config.boards);
        fill(form.elements.status, config.statuses);
        fill(form.elements.indicador, config.indicators);
        let filter = 'open';
        let editing = null;
        let shown = [];
        const filters = {
            open: (item) => item.status === 'aberto' || item.status === 'andamento',
            // "Reler as decisões do dia": o que foi aberto na reunião de hoje.
            today: (item) => item.committee_date === config.today,
            overdue: (item) => item.overdue,
            decisions: (item) => item.kind === 'decisao' && (item.status === 'aberto' || item.status === 'andamento'),
            done: (item) => item.status === 'concluido',
            all: () => true,
        };
        const text = (item) => `${item.number} ${item.subject} ${item.description} ${item.responsible} ${item.board_label} ${item.result}`.toLowerCase();
        const actionColumns = [
            { key: 'number', label: 'Nº', type: 'int' }, { key: 'committee_date', label: 'Data do comitê', type: 'date' }, { key: 'kind_label', label: 'Tipo' },
            { key: 'origin_label', label: 'Origem' }, { key: 'subject', label: 'Assunto', wrap: true }, { key: 'description', label: 'O que fazer', wrap: true },
            { key: 'responsible', label: 'Responsável' }, { key: 'board_label', label: 'Diretoria' }, { key: 'deadline', label: 'Prazo', type: 'date' },
            { key: 'status_label', label: 'Status' }, { key: 'result', label: 'Resultado', wrap: true },
        ];
        function renderTiles() {
            const tiles = byId('cmActionTiles');
            tiles.replaceChildren();
            const year = new Date(`${config.today}T12:00:00`).getFullYear();
            const asRows = (list) => list.map((item) => ({ ...item, __tone: item.overdue ? 'bad' : null }));
            tile(tiles, { label: 'Em aberto', help: 'abertas', value: N0.format(actions.filter(filters.open).length), accent: '--mx-chart-1', foot: 'aberto ou em andamento',
                drill: () => listResult('Ações e decisões em aberto', '', actionColumns, asRows(actions.filter(filters.open))) });
            tile(tiles, { label: 'Prazo vencido', help: 'vencidas', value: N0.format(actions.filter(filters.overdue).length), accent: '--mx-bad', tone: actions.some(filters.overdue) ? 'bad' : 'good',
                foot: 'sem conclusão', drill: () => listResult('Prazo vencido', 'Abertas com prazo antes de hoje', actionColumns, asRows(actions.filter(filters.overdue))) });
            tile(tiles, { label: 'Decisões da Diretoria', help: 'decisoes', value: N0.format(actions.filter(filters.decisions).length), accent: '--mx-cat-4', foot: 'em aberto',
                drill: () => listResult('Decisões da Diretoria em aberto', '', actionColumns, asRows(actions.filter(filters.decisions))) });
            tile(tiles, { label: `Concluídas em ${year}`, help: 'concluidas', value: N0.format(actions.filter((item) => item.status === 'concluido' && String(item.updated).includes(`/${year}`)).length),
                accent: '--mx-good', foot: 'com o resultado registrado', drill: () => listResult('Concluídas', '', actionColumns, asRows(actions.filter(filters.done))) });
        }
        function render() {
            document.querySelectorAll('[data-cm-filter]').forEach((button) => {
                button.classList.toggle('is-active', button.dataset.cmFilter === filter);
                button.setAttribute('aria-pressed', button.dataset.cmFilter === filter ? 'true' : 'false');
            });
            const term = (search.value || '').trim().toLowerCase();
            shown = actions.filter(filters[filter]).filter((item) => !term || text(item).includes(term));
            const columns = [{ label: 'Nº' }, { label: 'Data' }, { label: 'Tipo' }, { label: 'Origem' }, { label: 'Assunto' }, { label: 'O que fazer / decidir' },
                { label: 'Responsável' }, { label: 'Diretoria' }, { label: 'Prazo' }, { label: 'Status' }, { label: 'Resultado' }];
            drawTable(tableNode, columns, shown.map((item) => {
                const statusNode = document.createElement('span');
                badge(item.status === 'concluido' ? 'good' : item.status === 'cancelado' ? 'muted' : item.overdue ? 'bad' : item.status === 'andamento' ? 'info' : 'warn', item.status_label, statusNode);
                return {
                    className: item.overdue ? 'is-overdue' : '',
                    cells: [
                        { content: String(item.number), className: 'cm-strong' }, dateText(item.committee_date), item.kind_label, item.origin_label,
                        { content: item.subject, className: 'cm-wrap' }, { content: item.description, className: 'cm-wrap cm-long', title: item.description },
                        item.responsible, item.board_label, { content: dateText(item.deadline), className: item.overdue ? 'cm-bad cm-strong' : '' },
                        { content: statusNode }, { content: item.result || '—', className: 'cm-wrap cm-long', title: item.result },
                    ],
                };
            }), { clickable: true, empty: filter === 'open' ? 'Nenhuma ação em aberto.' : 'Nenhuma ação neste filtro.' });
            renderTiles();
        }
        const iso = (date) => date.toISOString().slice(0, 10);
        function open(item, prefill) {
            editing = item ? item.number : null;
            section.hidden = false;
            byId('cmActionFormTitle').textContent = item ? `Ação nº ${item.number}` : 'Nova ação ou decisão';
            const today = new Date(`${config.today}T12:00:00`);
            const values = item ? {
                data_comite: item.committee_date, tipo: item.kind, origem: item.origin, indicador: item.indicator, assunto: item.subject, descricao: item.description,
                responsavel: item.responsible, diretoria: item.board, prazo: item.deadline, status: item.status, resultado: item.result,
            } : {
                data_comite: config.today, tipo: 'plano', origem: prefill && prefill.indicator ? 'indicador' : 'comite', indicador: (prefill && prefill.indicator) || '',
                assunto: (prefill && prefill.subject) || '', descricao: '', responsavel: '', diretoria: 'comercial',
                prazo: iso(new Date(today.getFullYear(), today.getMonth() + 1, today.getDate())), status: 'aberto', resultado: '',
            };
            Object.entries(values).forEach(([name, value]) => { if (form.elements[name]) form.elements[name].value = value || ''; });
            setStatus(status, item && item.updated ? `Última edição: ${item.updated}` : '');
            section.scrollIntoView({ behavior: L.reduceMotion ? 'auto' : 'smooth', block: 'start' });
            form.elements[item ? 'status' : 'assunto'].focus({ preventScroll: true });
        }
        const close = () => { section.hidden = true; editing = null; };
        byId('cmActionNew').addEventListener('click', () => open(null));
        byId('cmActionCancel').addEventListener('click', close);
        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            const payload = Object.fromEntries(['data_comite', 'tipo', 'origem', 'indicador', 'assunto', 'descricao', 'responsavel', 'diretoria', 'prazo', 'status', 'resultado']
                .map((name) => [name, form.elements[name].value]));
            if (editing) payload.numero = editing;
            const button = byId('cmActionSave');
            button.disabled = true;
            setStatus(status, 'Salvando…');
            try {
                const result = await postJSON(config.save_url, payload);
                const index = actions.findIndex((item) => item.number === result.action.number);
                if (index >= 0) actions[index] = result.action;
                else actions = [result.action, ...actions];
                render();
                close();
                const saved = [...tableNode.querySelectorAll('tbody tr')].find((tr) => tr.firstChild && tr.firstChild.textContent === String(result.action.number));
                if (saved) saved.classList.add('is-flash');
            } catch (error) {
                setStatus(status, error.message, 'bad');
            } finally {
                button.disabled = false;
            }
        });
        document.querySelectorAll('[data-cm-filter]').forEach((button) => button.addEventListener('click', () => { filter = button.dataset.cmFilter; render(); }));
        search.addEventListener('input', render);
        onRows(tableNode, (index) => { if (shown[index]) open(shown[index]); });
        D.attach(tableNode, {
            label: (index) => (shown[index] ? `Ação nº ${shown[index].number}` : ''),
            table: () => ({ columns: actionColumns, rows: shown.map((item, index) => ({ ...item, __index: index, __tone: item.overdue ? 'bad' : null })) }),
            drill: (index) => {
                const item = shown[index];
                return {
                    title: `Ação nº ${item.number} · ${item.subject}`, subtitle: `${item.kind_label} · ${item.origin_label} · comitê de ${dateText(item.committee_date)}`,
                    summary: [{ label: 'Responsável', value: item.responsible, note: item.board_label }, { label: 'Prazo', value: dateText(item.deadline), tone: item.overdue ? 'bad' : null, note: item.overdue ? 'vencido' : '' },
                        { label: 'Status', value: item.status_label }],
                    sections: [{ key: 'campos', label: 'Ação', columns: [{ key: 'field', label: 'Campo' }, { key: 'value', label: 'Conteúdo', wrap: true }],
                        rows: [['O que fazer / decidir', item.description], ['Resultado / decisão tomada', item.result || '—'], ['Indicador', item.indicator || '—'], ['Última edição', item.updated || '—']]
                            .map(([field, value]) => ({ field, value })) }],
                };
            },
            canDrill: (index) => !!shown[index],
        });
        render();
        const hashNumber = Number(new URLSearchParams(window.location.hash.slice(1)).get('acao'));
        const target = actions.find((item) => item.number === hashNumber);
        if (target) { filter = filters.open(target) ? 'open' : 'all'; render(); open(target); }
        else if (config.prefill && config.prefill.subject) open(null, config.prefill);
    }

    // ------------------------------------------------------------------ Top 100 clientes
    function initTop() {
        const rows = read('cmTop') || [];
        const summary = read('cmTopSummary') || {};
        const tableNode = byId('cmTopTable');
        const search = byId('cmTopSearch');
        let mode = 'all';
        let shown = [];
        const tiles = byId('cmTopTiles');
        const year = config.year;
        const growth = summary.previous_total ? summary.total / summary.previous_total - 1 : null;
        const rowColumns = [
            { key: 'rank', label: '#', type: 'int' }, { key: 'name', label: 'Cliente (grupo)', href: 'href', sub: 'place' }, { key: 'rep', label: 'Representante' },
            { key: 'value', label: `Faturamento ${year}`, type: 'money', total: true, strong: true }, { key: 'order_value', label: `Valor do pedido ${year}`, type: 'money', total: true },
            { key: 'previous', label: `${year - 1}`, type: 'money', total: true },
            { key: 'change', label: 'Variação', type: 'pct', digits: 1, ratio: ['value', 'previous'] }, { key: 'kg', label: 'Peso', type: 'kg', total: true },
            { key: 'order_kg', label: 'Peso do pedido', type: 'kg', total: true },
            { key: 'price', label: 'R$/kg', type: 'dec', digits: 2, ratio: ['value', 'kg'] }, { key: 'orders', label: 'Pedidos', type: 'int', total: true },
            { key: 'months', label: 'Meses com compra', type: 'int' }, { key: 'last', label: 'Última compra' }, { key: 'abc', label: 'ABC' },
            { key: 'share', label: 'Participação', type: 'pct', digits: 1 }, { key: 'cumulative', label: 'Acumulada', type: 'pct', digits: 1 },
        ];
        tile(tiles, { label: 'Clientes com compra', help: 'top_count', value: N0.format(summary.count || 0), accent: '--mx-chart-1', foot: `${summary.abc ? summary.abc.A : 0} na curva A (80% do faturamento)` });
        tile(tiles, { label: 'Top 100', help: 'top_share_tile', value: pct(summary.top_share, 0), accent: '--mx-cat-2', foot: `do faturamento (${money(summary.top_total)} de ${money(summary.total)})`,
            drill: () => listResult('Top 100 clientes', '', rowColumns, rows) });
        const orderGap = summary.order_total ? summary.total / summary.order_total - 1 : null;
        tile(tiles, { label: `Valor do pedido ${year}`, help: 'top_order', value: money(summary.order_total), title: moneyFull(summary.order_total), accent: '--cm-order',
            foot: `faturado × pedido ${signedPct(orderGap)} · ${tons(summary.order_kg_total)} pedidas · Top 100: ${money(summary.top_order_total)}` });
        tile(tiles, { label: `Total contra ${year - 1}`, help: 'top_growth', value: signedPct(growth), accent: '--mx-cat-3', tone: finite(growth) ? (growth >= 0 ? 'good' : 'bad') : null,
            foot: `${money(summary.total)} contra ${money(summary.previous_total)} no mesmo período` });
        tile(tiles, { label: 'Compraram no ano anterior e não neste', help: 'top_lost', value: N0.format(summary.lost_count || 0), accent: '--mx-bad', tone: summary.lost_count ? 'bad' : null,
            foot: `${money(summary.lost_value)} faturados no mesmo período de ${year - 1}` });
        const filters = {
            all: () => true, down: (row) => finite(row.change) && row.change < 0, idle: (row) => row.idle, new: (row) => row.is_new,
        };
        function render() {
            document.querySelectorAll('[data-cm-top]').forEach((button) => { button.classList.toggle('is-active', button.dataset.cmTop === mode); button.setAttribute('aria-pressed', button.dataset.cmTop === mode ? 'true' : 'false'); });
            const term = (search.value || '').trim().toLowerCase();
            shown = rows.filter(filters[mode]).filter((row) => !term || `${row.name} ${row.rep} ${row.place}`.toLowerCase().includes(term));
            const columns = [{ label: '#', num: true }, { label: 'Cliente (grupo)' }, { label: 'Representante' }, { label: `Faturamento ${year}`, num: true, help: 'top_value' },
                { label: 'Valor do pedido', num: true, help: 'top_order' },
                { label: `${year - 1}`, num: true, help: 'top_prev' }, { label: 'Variação', num: true, help: 'top_var' }, { label: 'Peso', num: true, help: 'top_kg' },
                { label: 'Peso do pedido', num: true, help: 'top_order' }, { label: 'R$/kg', num: true, help: 'top_price' }, { label: 'Pedidos', num: true, help: 'top_orders' }, { label: 'Meses', num: true, help: 'top_months' },
                { label: 'Última compra' }, { label: 'ABC', help: 'top_abc' }, { label: 'Part.', num: true, help: 'top_share' }, { label: 'Acum.', num: true, help: 'top_cum' }];
            drawTable(tableNode, columns, shown.map((row) => {
                const name = document.createElement('span');
                if (row.href) { const link = h('a', null, row.name, name); link.href = row.href; } else name.textContent = row.name;
                if (row.is_new) badge('info', 'novo', name).classList.add('cm-tag');
                if (row.idle) badge('warn', 'sem compra recente', name).classList.add('cm-tag');
                const abc = document.createElement('span');
                badge(row.abc === 'A' ? 'good' : row.abc === 'B' ? 'info' : 'muted', row.abc, abc);
                return {
                    cells: [String(row.rank), { content: name, sub: [row.codes.length > 1 ? `${row.codes.length} códigos` : row.codes[0], row.place].filter(Boolean).join(' · ') }, row.rep,
                        { content: money(row.value), title: moneyFull(row.value), className: 'cm-strong' },
                        { content: row.order_value ? money(row.order_value) : '–', title: `${moneyFull(row.order_value)} · faturado × pedido ${signedPct(row.order_value ? row.value / row.order_value - 1 : null)}`, className: 'cm-order-cell' },
                        { content: money(row.previous), title: moneyFull(row.previous) },
                        { content: signedPct(row.change), className: finite(row.change) ? (row.change >= 0 ? 'cm-good' : 'cm-bad') : '' }, tons(row.kg),
                        { content: row.order_kg ? tons(row.order_kg) : '–', className: 'cm-order-cell' },
                        finite(row.price) ? N2.format(row.price) : '–', N0.format(row.orders), N0.format(row.months), row.last, { content: abc }, pct(row.share), pct(row.cumulative)],
                };
            }), { empty: 'Nenhum cliente neste filtro.' });
        }
        document.querySelectorAll('[data-cm-top]').forEach((button) => button.addEventListener('click', () => { mode = button.dataset.cmTop; render(); }));
        search.addEventListener('input', render);
        D.attach(tableNode, {
            label: (index) => (shown[index] ? shown[index].name : ''),
            table: () => ({ columns: rowColumns, rows: shown.map((row, index) => ({ ...row, __index: index })) }),
            drill: (index) => D.fetchJSON(`${config.detail_url}?grupo=${encodeURIComponent(shown[index].root)}&ano=${year}&mes=${config.month}&acumulado=1${config.branch ? `&filial=${config.branch.code}` : ''}`),
            canDrill: (index) => !!shown[index],
            actions: (index) => (shown[index] && shown[index].href ? [{ label: 'Abrir a ficha do cliente', href: shown[index].href }] : []),
        });
        render();
    }

    // ------------------------------------------------------------------ Metas e dados
    /* A grade do que não sai de consulta: metas por mês (faturamento e peso só nos meses sem meta no orçamento: os
       outros ficam travados, mostrando a meta dele), os números da Revisão Semanal e a tolerância. */
    function initGoals() {
        const grid = byId('cmGoalsGrid');
        const status = byId('cmGoalsStatus');
        const tolerance = byId('cmTolerance');
        const rows = [...(config.rows || []).map((row) => ({ ...row, kind: 'meta' })), ...(config.weekly || []).map((row) => ({ ...row, kind: 'semanal' }))];
        const AVG = new Set(['positivacao', 'perdidos']);
        const showTotal = (unit, value) => (finite(value) ? (unit === 'money' ? moneyFull(value) : Number.isInteger(value) ? N0.format(value) : N2.format(value)) : '');
        tolerance.value = finite(config.tolerance) ? String(Math.round(config.tolerance * 1000) / 10).replace('.', ',') : '';
        function totals(row, inputs) {
            const values = inputs.map((input) => (input.disabled ? Number(input.dataset.value) : parseTyped(input.value))).filter((value) => finite(value));
            if (!values.length) return '–';
            const sum = values.reduce((acc, value) => acc + value, 0);
            return AVG.has(row.key) ? `média ${showTotal(row.unit, sum / values.length)}` : showTotal(row.unit, sum);
        }
        const canEdit = !!config.can_edit;
        if (!canEdit) tolerance.disabled = true;
        // Meses fechados ("Fechar o mês"): as metas e os números do mês não mudam mais.
        const closedByMonth = new Map((config.closed || []).map((item) => [item.month, item]));
        const table = h('table', 'mx-table mx-table-compact cm-table cm-goals', null, grid);
        const head = h('tr', null, null, h('thead', null, null, table));
        h('th', null, 'Indicador', head);
        SHORT.forEach((label, index) => {
            const th = h('th', `is-num${closedByMonth.has(index + 1) ? ' is-closed' : ''}`, label, head);
            if (closedByMonth.has(index + 1)) {
                lockIcon(th);
                th.title = closedLabel(closedByMonth.get(index + 1));
            }
        });
        h('th', 'is-num', 'Ano', head).appendChild(helpButton('goals_total', 'ano'));
        const body = h('tbody', null, null, table);
        let firstWeekly = true;
        const inputs = rows.map((row) => {
            const tr = h('tr', row.kind === 'semanal' && firstWeekly ? 'cm-weekly' : null, null, body);
            if (row.kind === 'semanal') firstWeekly = false;
            const label = h('th', 'cm-row-label', row.kind === 'semanal' ? `${row.label} · Revisão Semanal` : row.label, tr);
            const lockedCount = (row.locked || []).filter(Boolean).length;
            if (lockedCount) h('small', null, lockedCount === 12 ? 'todos os meses vêm do orçamento' : `${lockedCount} mês(es) travado(s): meta do orçamento`, label);
            const cells = row.values.map((value, index) => {
                const td = h('td', 'is-num', null, tr);
                const input = h('input', 'mx-input cm-cell', null, td);
                input.inputMode = 'decimal';
                input.setAttribute('aria-label', `${row.label} · ${NAMES[index]}`);
                input.dataset.month = index + 1;
                const closedMonth = closedByMonth.get(index + 1);
                if (row.locked && row.locked[index]) {
                    // Travado: a meta do orçamento, curta para caber na célula (o valor inteiro fica na dica).
                    input.disabled = true;
                    input.value = row.unit === 'money' ? money(row.budget[index]) : row.unit === 'kg' ? N0.format(row.budget[index]) : show(row.unit, row.budget[index]);
                    input.dataset.value = row.budget[index];
                    input.title = `Meta do orçamento (Metas de Vendas): ${show(row.unit, row.budget[index], true)}. Não se digita aqui.`;
                    if (closedMonth) {
                        input.classList.add('is-closed');
                        input.title = `${input.title} ${closedLabel(closedMonth)}: o Painel usa a meta da foto do fechamento.`;
                    }
                } else if (closedMonth) {
                    // Mês fechado: o valor fica como foi fechado (vazio não conta no total do ano).
                    input.disabled = true;
                    input.value = plainNumber(value);
                    input.dataset.value = finite(value) ? value : 'NaN';
                    input.title = `${closedLabel(closedMonth)}: não muda mais.`;
                    input.classList.add('is-closed');
                } else {
                    input.value = plainNumber(value);
                    if (!canEdit) {
                        input.readOnly = true;
                        input.title = 'Só leitura: sem permissão para editar metas e dados do comitê';
                    }
                }
                return input;
            });
            const total = h('td', 'is-num cm-total', null, tr);
            const refresh = () => { total.textContent = totals(row, cells); };
            // Só leitura: nem digitar nem colar do Excel muda a grade.
            const open = canEdit ? cells.filter((input) => !input.disabled) : [];
            open.forEach((input, position) => {
                input.addEventListener('input', () => { input.classList.add('is-dirty'); refresh(); });
                // Colar do Excel: valores separados por tabulação preenchem a linha a partir da célula.
                input.addEventListener('paste', (event) => {
                    const textData = (event.clipboardData || window.clipboardData).getData('text');
                    const parts = textData.split(/\t|\r?\n/).filter((part) => part !== '');
                    if (parts.length < 2) return;
                    event.preventDefault();
                    parts.slice(0, open.length - position).forEach((part, offset) => { open[position + offset].value = part.trim(); open[position + offset].classList.add('is-dirty'); });
                    refresh();
                });
                input.addEventListener('keydown', (event) => {
                    if (event.key !== 'Enter') return;
                    event.preventDefault();
                    if (open[position + 1]) open[position + 1].focus();
                });
            });
            refresh();
            return { row, cells, open };
        });
        const erpRows = read('cmErpRows') || [];
        const erpNode = byId('cmErpGoals');
        const erpColumns = [{ label: '' }, ...SHORT.map((label) => ({ label, num: true })), { label: 'Ano', num: true, help: 'erp_total' }];
        drawTable(erpNode, erpColumns, erpRows.map((row) => {
            const total = row.values.filter(finite).reduce((acc, value) => acc + value, 0);
            return { cells: [{ content: row.label, className: 'cm-row-label' }, ...row.values.map((value) => (row.unit === 'kg' ? tons(value) : money(value))), row.unit === 'kg' ? tons(total) : money(total)] };
        }), { className: 'cm-series', empty: 'Sem metas de faturamento e peso para este ano.' });
        D.attach(erpNode, {
            name: 'Metas de faturamento e peso',
            table: () => ({
                columns: [{ key: 'month', label: 'Mês' }, ...erpRows.map((row, index) => ({ key: `v${index}`, label: row.label, type: row.unit === 'kg' ? 'kg' : 'money', total: true }))],
                rows: SHORT.map((label, month) => Object.fromEntries([['month', label], ...erpRows.map((row, index) => [`v${index}`, row.values[month]])])),
            }),
        });
        D.attach(grid, {
            name: 'Metas e números digitados',
            table: () => ({
                columns: [{ key: 'label', label: 'Indicador' }, ...SHORT.map((label, index) => ({ key: `m${index}`, label, type: 'dec', digits: 2 }))],
                rows: inputs.map(({ row, cells }) => Object.fromEntries([['label', row.label], ...cells.map((input, index) => {
                    const value = input.disabled ? Number(input.dataset.value) : parseTyped(input.value);
                    return [`m${index}`, finite(value) ? value : null];
                })])),
            }),
        });
        const saveButton = byId('cmGoalsSave');
        if (!saveButton) return;
        saveButton.addEventListener('click', async () => {
            const wrong = inputs.flatMap(({ open }) => open).find((input) => Number.isNaN(parseTyped(input.value)));
            if (wrong) {
                setStatus(status, `Valor inválido em ${wrong.getAttribute('aria-label')}.`, 'bad');
                wrong.focus();
                return;
            }
            // Só os meses digitáveis vão ao servidor ({mês: valor}); os travados pelo orçamento ficam de fora.
            const payload = { ano: config.year, metas: {}, tolerancia: tolerance.value.trim() };
            inputs.forEach(({ row, open }) => {
                const values = Object.fromEntries(open.map((input) => [input.dataset.month, input.value.trim()]));
                if (!open.length) return;
                if (row.kind === 'semanal') payload[row.key] = values;
                else payload.metas[row.key] = values;
            });
            const button = byId('cmGoalsSave');
            button.disabled = true;
            setStatus(status, 'Salvando…');
            try {
                const result = await postJSON(config.save_url, payload);
                inputs.forEach(({ cells }) => cells.forEach((input) => input.classList.remove('is-dirty')));
                setStatus(status, result.changed ? `${result.changed} valor(es) salvos.` : 'Nada mudou.', 'good');
            } catch (error) {
                setStatus(status, error.message, 'bad');
            } finally {
                button.disabled = false;
            }
        });
    }

    // ------------------------------------------------------------------ Ata do comitê
    function initMinutes() {
        const button = byId('cmPrint');
        if (button) button.addEventListener('click', () => window.print());
        const form = byId('cmMinutesForm');
        if (!form) return;
        const text = byId('cmMinutesText');
        const status = byId('cmMinutesStatus');
        const printed = byId('cmMinutesPrint');
        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            const save = form.querySelector('button[type="submit"]');
            save.disabled = true;
            setStatus(status, 'Salvando…');
            try {
                const result = await postJSON(config.note_url, { ano: config.year, mes: config.month, indicador: config.key, texto: text.value });
                printed.textContent = result.note.text || '—';
                setStatus(status, `Salvo: ${result.note.by}, ${result.note.at}`, 'good');
            } catch (error) {
                setStatus(status, error.message, 'bad');
            } finally {
                save.disabled = false;
            }
        });
    }

    initClose();
    if (byId('cmIndicators')) initPanel();
    if (byId('cmMinutes')) initMinutes();
    if (byId('cmActionsTable')) initActions();
    if (byId('cmTopTable')) initTop();
    if (byId('cmGoalsGrid')) initGoals();
})();
