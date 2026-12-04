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
        h('div', 'mx-kpi-label', spec.label, card);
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
            const slotGuess = (width - (narrow ? 60 : 74)) / Math.max(data.labels.length, 1);
            const barGuess = Math.min(slotGuess * 0.8, 60) / data.series.length;
            const labelMode = !options.label ? 'none' : barGuess >= 9 ? 'all' : slotGuess >= 14 ? 'current' : 'none';
            const height = (narrow ? 230 : (options.height || 290)) + (labelMode === 'none' ? 0 : 44);
            const pad = { top: labelMode === 'none' ? 14 : 58, right: 10, bottom: 26, left: narrow ? 50 : 64 };
            const root = svgNode('svg', { viewBox: `0 0 ${width} ${height}`, class: 'mx-live-svg cm-combo-svg', role: 'img', 'aria-label': data.label }, plot);
            const plotW = width - pad.left - pad.right;
            const plotH = height - pad.top - pad.bottom;
            const slot = plotW / Math.max(data.labels.length, 1);
            const x = (index) => pad.left + slot * index + slot / 2;
            const values = [...data.series.flatMap((series) => series.values), ...(data.goal || [])].filter(finite);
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
            if (labelMode !== 'none' && progress >= 1) {
                const last = data.series.length - 1;
                data.series.forEach((series, position) => {
                    if (labelMode === 'current' && position !== last) return;
                    series.values.forEach((value, index) => {
                        if (!finite(value) || value <= 0) return;
                        const cx = x(index) - group / 2 + bar * position + bar / 2;
                        const ty = y(value) - 4;
                        svgNode('text', {
                            x: cx.toFixed(1), y: ty.toFixed(1), transform: `rotate(-90 ${cx.toFixed(1)} ${ty.toFixed(1)})`, 'text-anchor': 'start', 'dominant-baseline': 'central',
                            class: `cm-bar-label${position === last ? ' is-current' : ''}`,
                        }, root).textContent = options.label(value);
                    });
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

    // ------------------------------------------------------------------ Painel (mini abas da planilha)
    function initPanel() {
        const data = read('cmData');
        if (!data) return;
        const { year, month } = data;
        const rows = data.rows;
        const byKey = Object.fromEntries(rows.map((row) => [row.key, row]));
        const keys = rows.map((row) => row.key);
        const monthTag = `${SHORT[month - 1]}/${String(year).slice(2)}`;
        const detailUrl = (key, accumulated, targetYear = year, targetMonth = month) => `${config.detail_url}?indicador=${encodeURIComponent(key)}&ano=${targetYear}&mes=${targetMonth}${accumulated ? '&acumulado=1' : ''}`;
        const good = (row, change) => (finite(change) ? ((row.dir === 'down' ? change <= 0 : change >= 0) ? 'good' : 'bad') : null);
        const toneClass = (row, change) => (good(row, change) ? `cm-${good(row, change)}` : '');
        const tolerance = finite(data.tolerance) ? `${N1.format(data.tolerance * 100).replace(',0', '')}%` : '–';
        const VALUE_TYPE = { money: 'money', kg: 'kg', int: 'dec', price: 'dec' };
        const signed = (unit, value) => (finite(value) ? `${value > 0 ? '+' : ''}${show(unit, value)}` : '–');

        // ---- o que não sai de consulta: botão "Preencher" (metas sem fonte e números da Revisão Semanal)
        const manual = data.manual || { goals: {}, weekly: {} };
        // Metas e dados digitados só para quem tem "Editar metas e dados do comitê" no cadastro (ou é administrador).
        const canEdit = !!config.can_edit;
        const AVERAGE = new Set(['positivacao', 'perdidos']);
        const UNIT_HINT = { money: 'Valores em R$.', kg: 'Valores em kg (o painel mostra em toneladas).', int: 'Quantidades inteiras.', price: 'Valores em R$/kg.' };
        const locked = (key, index) => !!(manual.goals[key] && manual.goals[key].locked[index]);
        const missingGoal = (key) => !!byKey[key] && SHORT.some((_, index) => !finite(byKey[key].series.goal[index]) && !locked(key, index));
        // Onde se digita a meta de um indicador: a dele; o ticket sai da meta de pedidos e o preço, das de faturamento e peso.
        function goalTarget(row) {
            if (!canEdit) return null;
            if (row.key === 'ticket') return 'pedidos';
            if (row.key === 'preco') return ['faturamento', 'peso'].find(missingGoal) || null;
            const entry = manual.goals[row.key];
            return entry && entry.locked.some((item) => !item) ? row.key : null;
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
                months: SHORT.map((label, index) => ({
                    label, month: index + 1, value: entry.values[index], locked: entry.locked[index], lockedValue: entry.budget ? entry.budget[index] : null,
                    lockedText: 'Meta do orçamento: altere em Metas de Vendas', title: typedBy(entry, index),
                })),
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
                    if (status === 'abaixo') foot = `${missingNotes('abaixo')} sem justificativa · ${rows.filter((row) => row.status === 'abaixo' && !row.note.action).length} sem ação vinculada`;
                    else if (status === 'atencao' && missingNotes('atencao')) foot = `${missingNotes('atencao')} sem a justificativa obrigatória`;
                    else if (status === 'no_alvo') foot = 'justificativa opcional';
                    else if (status === 'sem_meta') foot = canEdit ? 'botão "preencher" na coluna Meta' : 'sem meta digitada';
                    tile(tiles, { label, value: N0.format(counts[status]), accent, tone: counts[status] ? tone : null, foot, drill: statusDrill(status, label) });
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
            { label: 'Indicador' }, { label: 'Real mês', num: true }, { label: 'Meta mês', num: true }, { label: 'R/M', num: true },
            { label: `vs ${SHORT[month - 1]}/${String(year - 1).slice(2)}`, num: true },
            { label: 'Real acum.', num: true, className: 'cm-acc' }, { label: 'Meta acum.', num: true, className: 'cm-acc' }, { label: 'R/M acum.', num: true, className: 'cm-acc' },
            { label: `Acum. vs ${year - 1}`, num: true, className: 'cm-acc' }, { label: 'Status' }, { label: 'Justificativa' }, { label: 'Ação' },
        ];
        let selected = null;
        function renderIndicators() {
            const tableRows = rows.map((row, index) => {
                const label = document.createElement('span');
                label.className = 'cm-indicator';
                h('span', `cm-dir is-${row.dir}`, row.dir === 'down' ? '↓' : '↑', label);
                label.appendChild(document.createTextNode(` ${row.label}`));
                const status = document.createElement('span');
                badge(TONE[row.status] || 'info', row.status_label, status);
                const note = document.createElement('span');
                note.className = 'cm-note-cell';
                if (row.note.text) note.textContent = row.note.text;
                else noteButton(note, row);
                let action = '—';
                if (row.note.action) {
                    action = document.createElement('a');
                    action.href = `${config.actions_url}#acao=${row.note.action}`;
                    action.textContent = `nº ${row.note.action}`;
                } else if (row.status === 'abaixo') {
                    action = document.createElement('span');
                    badge('bad', 'falta', action);
                }
                const acc = 2 * index + 1;
                return {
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
                rows: rows.map((row, index) => ({
                    label: row.label, real: show(row.unit, row.real, true), goal: show(row.unit, row.goal, true), rm: signedPct(row.rm),
                    previous: show(row.unit, row.previous, true), acc_real: show(row.unit, row.acc_real, true), acc_goal: show(row.unit, row.acc_goal, true),
                    acc_rm: signedPct(row.acc_rm), status: row.status_label, note: row.note.text, action: row.note.action || '', __index: 2 * index,
                    __tone: row.status === 'abaixo' ? 'bad' : row.status === 'atencao' ? 'warn' : null,
                })),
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
            describe: (index) => `${NAMES[index]}: real ${show(detail.unit, detail.series.real[index], true)}, meta ${show(detail.unit, detail.series.goal[index], true)}`,
            tip: (index) => {
                const series = detail.series;
                const lines = [{ text: `${NAMES[index].replace(/^./, (letter) => letter.toUpperCase())}`, strong: true }];
                [...YEARS].reverse().forEach(([key, label, color]) => lines.push({ text: `Real ${label}: ${show(detail.unit, series[key][index], true)}`, swatch: color }));
                if (finite(series.goal[index])) lines.push({ text: `Meta ${year}: ${show(detail.unit, series.goal[index], true)}`, swatch: '--cm-goal' });
                if (finite(series.real[index]) && series.goal[index]) lines.push({ text: `R/M: ${signedPct(series.real[index] / series.goal[index] - 1)}` });
                if (finite(series.real[index]) && series.previous[index]) lines.push({ text: `${year} × ${year - 1}: ${signedPct(series.real[index] / series.previous[index] - 1)}` });
                if (index + 1 !== month && finite(series.real[index])) lines.push({ text: 'Clique: analisar este mês' });
                if (finite(series.real[index])) lines.push({ text: D.hint || 'Botão direito: expandir dados', hint: true });
                return lines;
            },
            onSelect: (index) => { if (index + 1 !== month && finite(detail.series.real[index])) window.location.href = `?ano=${year}&mes=${index + 1}#aba=${detail.key}`; },
            table: () => ({
                columns: [{ key: 'month', label: 'Mês' }, ...[...YEARS].reverse().map(([key, label]) => ({ key, label: `Real ${label}`, type: VALUE_TYPE[detail.unit] || 'dec' })),
                    { key: 'goal', label: `Meta ${year}`, type: VALUE_TYPE[detail.unit] || 'dec' }],
                rows: SHORT.map((label, index) => ({
                    month: label, real: detail.series.real[index], previous: detail.series.previous[index], previous2: detail.series.previous2[index], goal: detail.series.goal[index], __index: index,
                })),
            }),
            drill: (index) => D.fetchJSON(detailUrl(detail.key, false, year, index + 1)),
            canDrill: (index) => finite(detail.series.real[index]),
        });
        const detailTable = byId('cmDetailTable');
        const facts = byId('cmDetailFacts');
        const noteText = byId('cmNoteText');
        const noteAction = byId('cmNoteAction');
        const noteStatus = byId('cmNoteStatus');
        const datalist = byId('cmActionList');
        actions.forEach((item) => { const option = h('option', null, null, datalist); option.value = item.number; option.label = `${item.number} · ${item.subject} (${item.status_label})`; });

        function drawSheetTiles() {
            const node = byId('cmSheetTiles');
            node.replaceChildren();
            const tone = { abaixo: 'bad', atencao: 'warn', no_alvo: 'good' }[detail.status] || null;
            tile(node, {
                label: `Real · ${monthTag}`, value: show(detail.unit, detail.real), title: show(detail.unit, detail.real, true), accent: '--cm-year-0', tone,
                foot: finite(detail.goal) && finite(detail.real) ? `R/M ${signedPct(detail.rm)} · ${detail.status_label}` : detail.status_label,
                drill: () => D.fetchJSON(detailUrl(detail.key, false)), canDrill: () => finite(detail.real),
            });
            const origin = (detail.goal_origin || [])[month - 1];
            const goalSource = origin === 'manual' ? 'digitada (botão Preencher ou "Metas e dados")' : origin === 'orcamento' ? 'orçamento do ano (Metas de Vendas)'
                : origin === 'calculada' ? (detail.key === 'ticket' ? 'meta de faturamento ÷ meta de pedidos' : 'meta de faturamento ÷ meta de peso')
                    : detail.key === 'ticket' ? 'sem meta de pedidos (o ticket sai dela)' : detail.key === 'preco' ? 'sem meta de faturamento ou de peso'
                        : canEdit ? 'não existe no ERP: preencher' : 'não existe no ERP (só leitura para você)';
            const goalCard = tile(node, {
                label: `Meta · ${monthTag}`, value: finite(detail.goal) ? show(detail.unit, detail.goal) : 'sem meta', title: show(detail.unit, detail.goal, true), accent: '--cm-goal',
                foot: goalSource, actions: detail.manual_goal || detail.key === 'ticket' ? () => [{ label: 'Abrir Metas e dados', href: config.goals_url }] : null,
            });
            const target = goalTarget(detail);
            if (target) {
                const what = target === detail.key ? 'meta' : `meta de ${byKey[target].tab.toLowerCase()}`;
                fillButton(goalCard, `${finite(detail.goal) && !missingGoal(target) ? 'Editar' : 'Preencher'} ${what}`, () => openGoal(target, month), { className: 'cm-tile-fill' });
            }
            tile(node, {
                label: `vs ${SHORT[month - 1]}/${String(year - 1).slice(2)}`, value: signedPct(detail.vs_previous), accent: '--cm-year-1', tone: good(detail, detail.vs_previous),
                foot: `${year - 1}: ${show(detail.unit, detail.previous)} · ${year - 2}: ${show(detail.unit, detail.series.previous2[month - 1])}`,
                drill: () => D.fetchJSON(detailUrl(detail.key, false, year - 1, month)), canDrill: () => finite(detail.previous),
            });
            tile(node, {
                label: `Acumulado jan a ${SHORT[month - 1].toLowerCase()}`, value: show(detail.unit, detail.acc_real), title: show(detail.unit, detail.acc_real, true), accent: '--mx-cat-3',
                tone: good(detail, detail.acc_rm), foot: `R/M ${signedPct(detail.acc_rm)} · vs ${year - 1} ${signedPct(detail.acc_vs_previous)}`,
                drill: () => D.fetchJSON(detailUrl(detail.key, true)), canDrill: () => finite(detail.acc_real),
            });
        }
        function drawLegend() {
            const legend = byId('cmDetailLegend');
            legend.replaceChildren();
            YEARS.forEach(([_key, label, color]) => {
                const item = h('span', null, null, legend);
                h('i', null, null, item).style.background = `var(${color})`;
                item.appendChild(document.createTextNode(`Real ${label}`));
            });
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
            const tableColumns = [{ label: '' }, ...SHORT.map((label, index) => ({ label, num: true, className: index + 1 === month ? 'cm-month' : '' })), { label: `Acum. até ${SHORT[month - 1]}`, num: true, className: 'cm-acc' }];
            const ratio = (top, bottom) => top.map((value, index) => (finite(value) && finite(bottom[index]) && bottom[index] ? value / bottom[index] - 1 : null));
            const accBefore = accumulate(detail.key, 'previous', month);
            const accBefore2 = accumulate(detail.key, 'previous2', month);
            const lines = [
                [`Real ${year}`, series.real, accumulate(detail.key, 'real', month), 'value'],
                [`Real ${year - 1}`, series.previous, accBefore, 'value'],
                [`Real ${year - 2}`, series.previous2, accBefore2, 'value'],
                [`Meta ${year}`, series.goal, accumulate(detail.key, 'goal', month), 'value'],
                ['R/M', ratio(series.real, series.goal), detail.acc_rm, 'pct'],
                [`${String(year).slice(2)} × ${String(year - 1).slice(2)}`, ratio(series.real, series.previous), detail.acc_vs_previous, 'pct'],
                [`${String(year - 1).slice(2)} × ${String(year - 2).slice(2)}`, ratio(series.previous, series.previous2), finite(accBefore) && accBefore2 ? accBefore / accBefore2 - 1 : null, 'pct'],
            ];
            drawTable(detailTable, tableColumns, lines.map(([label, values, acc, kind]) => ({
                className: kind === 'pct' ? 'cm-pct-row' : '',
                cells: [{ content: label, className: 'cm-row-label' },
                    ...values.map((value, index) => ({
                        content: kind === 'pct' ? signedPct(value) : show(detail.unit, value),
                        className: [index + 1 === month ? 'cm-month' : '', kind === 'pct' ? toneClass(detail, value) : ''].filter(Boolean).join(' '),
                    })),
                    { content: kind === 'pct' ? signedPct(acc) : show(detail.unit, acc), className: kind === 'pct' ? toneClass(detail, acc) : 'cm-strong' }],
            })), { className: 'cm-series' });
        }
        function drawFacts() {
            facts.replaceChildren();
            const statusText = ['no_alvo', 'atencao', 'abaixo'].includes(detail.status)
                ? `${detail.status_label} (tolerância "Atenção": ${tolerance}${detail.dir === 'down' ? ', quanto menor, melhor' : ''})` : detail.status_label;
            [['Definição', detail.definition], ['Fonte', detail.source], ['Status', statusText],
                ['Meta', detail.typed_goal ? 'Digitada no botão "Preencher" ou em "Metas e dados" (não existe no ERP nem na planilha)'
                    : detail.key === 'ticket' || detail.key === 'preco' ? 'Calculada das metas de faturamento, pedidos e peso'
                        : 'Orçamento do ano: Metas de Vendas (USU_TORCMET) ou o orçamento do PBIX; nos meses sem ele, a digitada no botão "Preencher"']]
                .forEach(([term, value]) => { const item = h('div', null, null, facts); h('dt', null, term, item); h('dd', null, value, item); });
        }
        function select(key) {
            detail = byKey[key] || rows[0];
            selected = detail.key;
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
            });
            drawLegend();
            drawSeries();
            drawFacts();
            noteText.value = detail.note.text || '';
            noteAction.value = detail.note.action || '';
            const required = !!detail.note_required;
            const requiredNode = byId('cmNoteRequired');
            requiredNode.textContent = required ? 'obrigatória' : 'opcional';
            requiredNode.className = `cm-required${required ? ' is-required' : ''}`;
            noteText.placeholder = required ? 'Ex.: queda de 12% em bobina mono por parada de 9 dias na extrusora 3; carteira de 180 t para o próximo mês.'
                : detail.status === 'no_alvo' ? 'Opcional: o que explica o bom resultado. Ex.: alta de 18% puxada por bobina laminada (+R$ 1,5 mi) e 27 clientes a mais que no ano anterior.'
                    : 'Opcional: um comentário sobre o indicador no mês.';
            let hint = '';
            if (required) hint = detail.status === 'abaixo' ? 'Abaixo da meta: a justificativa é obrigatória; informe também o nº da ação.' : 'Em atenção (abaixo da meta, dentro da tolerância): a justificativa é obrigatória.';
            setStatus(noteStatus, detail.note.by ? `Última edição: ${detail.note.by}, ${detail.note.at}` : hint, detail.note.by ? null : (required ? 'warn' : null));
            byId('cmNewAction').href = `${config.actions_url}?assunto=${encodeURIComponent(`${detail.label} · ${SHORT[month - 1]}/${year}`)}&indicador=${encodeURIComponent(detail.key)}`;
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
            if (detail.note_required && !noteText.value.trim()) {
                setStatus(noteStatus, 'A justificativa é obrigatória: o indicador está abaixo da meta. Escreva o fato e o número.', 'bad');
                noteText.focus();
                return;
            }
            const button = byId('cmNoteSave');
            button.disabled = true;
            setStatus(noteStatus, 'Salvando…');
            try {
                const result = await postJSON(config.note_url, { ano: year, mes: month, indicador: detail.key, texto: noteText.value, acao: noteAction.value.trim() });
                detail.note = result.note;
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
        let composition = null;
        let compositionLoad = null;
        let compositionView = null;
        function loadComposition() {
            if (!compositionLoad) {
                compositionLoad = fetch(`${config.detail_url}?composicao=1&ano=${year}&mes=${month}`, { credentials: 'same-origin', headers: { Accept: 'application/json' } })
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
            const tableColumns = [{ label: name }, { label: composition.label, num: true }, { label: composition.previous_label, num: true }, { label: 'Diferença', num: true }, { label: 'Variação', num: true }];
            if (share) tableColumns.push({ label: 'Part.', num: true });
            if (volume) tableColumns.push({ label: volume === 'kg' ? `Peso ${composition.label}` : `Pedidos ${composition.label}`, num: true });
            compositionView = { chosen, unit, share, volume, name, rows: chosen.rows };
            const total = item.total;
            const totalDelta = finite(total.now) && finite(total.before) ? total.now - total.before : null;
            drawTable(compositionNode, tableColumns, chosen.rows.map((row, index) => {
                let label = row.label;
                if (row.href) { label = document.createElement('a'); label.href = row.href; label.textContent = row.label; }
                const cells = [
                    { content: label, sub: row.sub || null, className: 'cm-wrap' },
                    { content: show(unit, row.now), title: show(unit, row.now, true), className: 'cm-strong' },
                    { content: show(unit, row.before), title: show(unit, row.before, true) },
                    { content: signed(unit, row.delta), className: toneClass(detail, row.delta) },
                    { content: signedPct(row.change), className: toneClass(detail, row.change) },
                ];
                if (share) cells.push(pct(row.share));
                if (volume) cells.push(volume === 'kg' ? tons(row.volume) : N0.format(row.volume || 0));
                return { index, cells };
            }), {
                className: 'cm-composition', empty: 'Nada neste mês nem no mesmo mês do ano anterior.',
                footer: [`Total ${detail.tab.toLowerCase()}`, show(unit, total.now), show(unit, total.before), signed(unit, totalDelta), signedPct(finite(total.now) && total.before ? total.now / total.before - 1 : null),
                    ...(share ? ['100%'] : []), ...(volume ? [''] : [])],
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
            const tableColumns = [{ label: 'Cliente' }, { label: 'Situação' }, { label: `Faturamento ${composition.label}`, num: true },
                { label: `Faturamento ${composition.previous_label}`, num: true }, { label: 'Diferença', num: true }, { label: 'Variação', num: true }];
            compositionView = { buyers: true, rows };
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
                        { content: row.value_before ? money(row.value_before) : '–', title: moneyFull(row.value_before) },
                        { content: `${delta > 0 ? '+' : ''}${money(delta)}`, className: delta > 0 ? 'cm-good' : delta < 0 ? 'cm-bad' : '' },
                        { content: signedPct(row.value_before ? row.value_now / row.value_before - 1 : null), className: row.value_before ? (row.value_now >= row.value_before ? 'cm-good' : 'cm-bad') : '' },
                    ],
                };
            }), {
                className: 'cm-composition', empty: 'Nenhum cliente nesta situação.',
                footer: [`Total (${N0.format(rows.length)} ${rows.length === 1 ? 'cliente' : 'clientes'})`, '', money(totalNow), money(totalBefore),
                    `${totalNow - totalBefore > 0 ? '+' : ''}${money(totalNow - totalBefore)}`, signedPct(totalBefore ? totalNow / totalBefore - 1 : null)],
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
                            { key: 'value_before', label: `Faturamento ${composition.previous_label}`, type: 'money', total: true },
                            { key: 'delta_value', label: 'Diferença', type: 'money', total: true }],
                        rows: compositionView.rows.map((row, index) => ({
                            ...row, situation_label: BUYER_SITUATION[row.situation].label, delta_value: (row.value_now || 0) - (row.value_before || 0), __index: index,
                        })),
                    };
                }
                const { unit, share, volume, name } = compositionView;
                const type = VALUE_TYPE[unit] || 'dec';
                const columns = [{ key: 'label', label: name, sub: 'sub', href: 'href' }, { key: 'now', label: composition.label, type, total: share, strong: true },
                    { key: 'before', label: composition.previous_label, type, total: share }, { key: 'delta', label: 'Diferença', type, total: share },
                    { key: 'change', label: 'Variação', type: 'pct', digits: 1 }];
                if (share) columns.push({ key: 'share', label: 'Participação', type: 'pct', digits: 1 });
                if (volume) columns.push({ key: 'volume', label: volume === 'kg' ? 'Peso' : 'Pedidos', type: volume === 'kg' ? 'kg' : 'int', total: true });
                return { columns, rows: compositionView.rows.map((row, index) => ({ ...row, __index: index })) };
            },
            drill: (index) => D.fetchJSON(`${config.detail_url}?grupo=${encodeURIComponent(compositionView.rows[index].root)}&ano=${year}&mes=${month}`),
            canDrill: (index) => !!(compositionView && compositionView.rows[index] && compositionView.rows[index].root),
            actions: (index) => {
                const row = compositionView && compositionView.rows[index];
                return row && row.href ? [{ label: 'Abrir a ficha do cliente', href: row.href }] : [];
            },
        });

        // ---- Dados: a aba "Dados" da planilha (real do ERP, metas e calculados), desenhada na 1ª vez que abre
        const SERIES = [['real', `Real ${year}`, 0], ['previous', `Real ${year - 1}`, 1], ['previous2', `Real ${year - 2}`, 2], ['goal', `Meta ${year}`, null]];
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
            h('th', 'is-num cm-acc', `Acum. até ${SHORT[month - 1]}`, head);
            rows.forEach((row, group) => {
                const body = h('tbody', group % 2 ? 'cm-data-odd' : null, null, grid);
                SERIES.forEach(([series, label, offset], position) => {
                    const tr = h('tr', series === 'goal' ? 'cm-data-goal' : null, null, body);
                    if (!position) {
                        const th = h('th', 'cm-data-group', null, tr);
                        th.rowSpan = SERIES.length;
                        th.scope = 'rowgroup';
                        const open = h('button', 'cm-data-open', row.label, th);
                        open.type = 'button';
                        open.title = `Abrir a aba ${row.tab}`;
                        open.addEventListener('click', () => openSheet(row.key, { scroll: true }));
                        const origin = row.typed_goal ? 'meta digitada' : CALCULATED.has(row.key) ? 'calculado' : 'meta do orçamento';
                        h('span', 'mx-cell-sub', `${row.dir === 'down' ? 'quanto menor, melhor · ' : ''}${origin}`, th);
                    }
                    const seriesCell = h('td', 'cm-data-series', label, tr);
                    const target = series === 'goal' ? goalTarget(row) : null;
                    if (target) {
                        const pending = missingGoal(target);
                        fillButton(seriesCell, pending ? 'preencher' : 'editar', () => openGoal(target, month), {
                            quiet: !pending, title: `${pending ? 'Preencher' : 'Editar'} a meta de ${byKey[target].tab.toLowerCase()}${target === row.key ? '' : ` (${row.tab.toLowerCase()} sai dela)`}`,
                        });
                    }
                    const values = row.series[series];
                    const line = dataLines.length;
                    const acc = accumulate(row.key, series, month);
                    dataLines.push({ row, series, label, offset, values, acc });
                    values.forEach((value, index) => {
                        const missing = series === 'goal' && !finite(value) && (row.typed_goal || (row.manual_goal && !locked(row.key, index)));
                        // Como a planilha: amarelo = falta, cinza = calculado, texto azul = dado digitado.
                        const typed = series === 'goal' && finite(value) && (row.goal_origin || [])[index] === 'manual';
                        const classes = ['is-num', index + 1 === month ? 'cm-month' : '', missing ? 'is-missing' : '', CALCULATED.has(row.key) ? 'is-calc' : '', typed ? 'is-typed' : ''].filter(Boolean).join(' ');
                        const td = h('td', classes, finite(value) ? show(row.unit, value) : '–', tr);
                        td.title = finite(value) ? `${row.tab} · ${label} · ${SHORT[index]}: ${show(row.unit, value, true)}` : (missing ? 'Falta a meta: digitar em "Metas e dados"' : '');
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
                label: 'Projeção do mês corrente vs meta', value: money(current.projection_value), title: moneyFull(current.projection_value), accent: '--mx-chart-1',
                tone: finite(ratio) ? (ratio >= 1 ? 'good' : ratio >= 0.95 ? 'warn' : 'bad') : null,
                foot: finite(ratio) ? `${pct(ratio, 0)} da meta${current.goal_manual ? ' digitada' : ''} de ${money(current.goal_value)} · faturado ${money(current.billed_value)} + carteira do mês` : 'sem meta no mês',
                drill: () => ({
                    title: `Projeção de ${current.month_label}`, subtitle: `Faturado no mês + carteira com entrega no mês (atrasados entram no mês) · ${current.basis_label}`,
                    summary: [{ label: 'Projeção', value: moneyFull(current.projection_value), note: tons(current.projection_kg) }, { label: 'Meta', value: moneyFull(current.goal_value), note: tons(current.goal_kg) },
                        { label: 'Projeção ÷ meta', value: pct(ratio, 0), note: finite(current.pace) ? `ritmo do mês: ${pct(current.pace, 0)} dos dias úteis` : '' }],
                    sections: [{ key: 'composicao', label: 'Composição', columns: [{ key: 'part', label: 'Parte' }, { key: 'value', label: 'Valor', type: 'money', total: true }, { key: 'kg', label: 'Peso', type: 'kg', total: true }],
                        rows: [{ part: 'Faturado no mês', value: current.billed_value, kg: current.billed_kg }, { part: 'Carteira a faturar no mês', value: current.projection_value - current.billed_value, kg: current.projection_kg - current.billed_kg }] }],
                }),
                actions: () => [{ label: 'Abrir no painel Orçamento', href: `/dashes/orcamento/#m=${new Date(`${data.today}T12:00:00`).getMonth() + 1}` }],
            });
            // Pedidos em risco: o valor da Revisão Semanal, se foi digitado; senão, os pedidos em atraso do ERP.
            const riskTyped = finite(current.risk_value);
            const risk = riskTyped ? current.risk_value : current.late_value;
            const riskCard = tile(currentNode, {
                label: riskTyped ? 'Pedidos em risco (Revisão Semanal)' : 'Pedidos em risco (atraso)', value: money(risk), title: moneyFull(risk), accent: '--mx-bad', tone: risk ? 'bad' : 'good',
                foot: riskTyped ? `${current.risk_note || 'valor digitado'} · em atraso no ERP: ${money(current.late_value)}`
                    : `${N0.format(current.late_orders)} pedido(s) com entrega vencida · ${tons(current.late_kg)} · sem o valor da Revisão Semanal`,
                drill: () => ({ title: 'Pedidos em risco', subtitle: 'Itens em aberto com entrega vencida (a lista completa está no painel Orçamento, cartão "Pedidos em atraso")',
                    summary: [...(riskTyped ? [{ label: 'Revisão Semanal', value: moneyFull(current.risk_value), note: current.risk_note || 'valor digitado' }] : []),
                        { label: 'Em atraso no ERP', value: moneyFull(current.late_value) }, { label: 'Peso', value: tons(current.late_kg) }, { label: 'Pedidos', value: N0.format(current.late_orders) }], sections: [] }),
                actions: () => [{ label: 'Ver os pedidos no painel Orçamento', href: '/dashes/orcamento/' }],
            });
            if (canEdit) fillButton(riskCard, riskTyped ? 'Editar valor' : 'Informar valor', () => openWeekly('pedidos_risco'), { className: 'cm-tile-fill' });
            const opportunityCard = tile(currentNode, {
                label: 'Oportunidades abertas (ponderado)', value: finite(current.opportunities) ? money(current.opportunities) : 'não informado', title: moneyFull(current.opportunities), accent: '--mx-cat-3',
                foot: finite(current.opportunities) ? (current.opportunities_note || 'da Revisão Semanal') : 'sem fonte no ERP: preencher com o valor da Revisão Semanal',
                actions: () => [{ label: 'Ver em Metas e dados', href: config.goals_url || '/dashes/comite/metas/' }],
            });
            if (canEdit) fillButton(opportunityCard, finite(current.opportunities) ? 'Editar valor' : 'Preencher', () => openWeekly('oportunidades'), { className: 'cm-tile-fill' });
            tile(currentNode, {
                label: 'Decisões pedidas à Diretoria', value: N0.format(data.counters.decisions_open), accent: '--mx-cat-4',
                foot: 'em aberto', drill: () => listResult('Decisões da Diretoria em aberto', 'Tipo "Decisão da Diretoria", ainda não concluídas', actionColumns,
                    actions.filter((item) => item.open && item.kind === 'decisao').map(actionRow)),
            });
            tile(currentNode, {
                label: 'Ações e decisões com prazo vencido', value: N0.format(data.counters.overdue), accent: '--mx-bad', tone: data.counters.overdue ? 'bad' : 'good',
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
            tile(tiles, { label: 'Em aberto', value: N0.format(actions.filter(filters.open).length), accent: '--mx-chart-1', foot: 'aberto ou em andamento',
                drill: () => listResult('Ações e decisões em aberto', '', actionColumns, asRows(actions.filter(filters.open))) });
            tile(tiles, { label: 'Prazo vencido', value: N0.format(actions.filter(filters.overdue).length), accent: '--mx-bad', tone: actions.some(filters.overdue) ? 'bad' : 'good',
                foot: 'sem conclusão', drill: () => listResult('Prazo vencido', 'Abertas com prazo antes de hoje', actionColumns, asRows(actions.filter(filters.overdue))) });
            tile(tiles, { label: 'Decisões da Diretoria', value: N0.format(actions.filter(filters.decisions).length), accent: '--mx-cat-4', foot: 'em aberto',
                drill: () => listResult('Decisões da Diretoria em aberto', '', actionColumns, asRows(actions.filter(filters.decisions))) });
            tile(tiles, { label: `Concluídas em ${year}`, value: N0.format(actions.filter((item) => item.status === 'concluido' && String(item.updated).includes(`/${year}`)).length),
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
            { key: 'value', label: `Faturamento ${year}`, type: 'money', total: true, strong: true }, { key: 'previous', label: `${year - 1}`, type: 'money', total: true },
            { key: 'change', label: 'Variação', type: 'pct', digits: 1, ratio: ['value', 'previous'] }, { key: 'kg', label: 'Peso', type: 'kg', total: true },
            { key: 'price', label: 'R$/kg', type: 'dec', digits: 2, ratio: ['value', 'kg'] }, { key: 'orders', label: 'Pedidos', type: 'int', total: true },
            { key: 'months', label: 'Meses com compra', type: 'int' }, { key: 'last', label: 'Última compra' }, { key: 'abc', label: 'ABC' },
            { key: 'share', label: 'Participação', type: 'pct', digits: 1 }, { key: 'cumulative', label: 'Acumulada', type: 'pct', digits: 1 },
        ];
        tile(tiles, { label: 'Clientes com compra', value: N0.format(summary.count || 0), accent: '--mx-chart-1', foot: `${summary.abc ? summary.abc.A : 0} na curva A (80% do faturamento)` });
        tile(tiles, { label: 'Top 100', value: pct(summary.top_share, 0), accent: '--mx-cat-2', foot: `do faturamento (${money(summary.top_total)} de ${money(summary.total)})`,
            drill: () => listResult('Top 100 clientes', '', rowColumns, rows) });
        tile(tiles, { label: `Total contra ${year - 1}`, value: signedPct(growth), accent: '--mx-cat-3', tone: finite(growth) ? (growth >= 0 ? 'good' : 'bad') : null,
            foot: `${money(summary.total)} contra ${money(summary.previous_total)} no mesmo período` });
        tile(tiles, { label: 'Compraram no ano anterior e não neste', value: N0.format(summary.lost_count || 0), accent: '--mx-bad', tone: summary.lost_count ? 'bad' : null,
            foot: `${money(summary.lost_value)} faturados no mesmo período de ${year - 1}` });
        const filters = {
            all: () => true, down: (row) => finite(row.change) && row.change < 0, idle: (row) => row.idle, new: (row) => row.is_new,
        };
        function render() {
            document.querySelectorAll('[data-cm-top]').forEach((button) => { button.classList.toggle('is-active', button.dataset.cmTop === mode); button.setAttribute('aria-pressed', button.dataset.cmTop === mode ? 'true' : 'false'); });
            const term = (search.value || '').trim().toLowerCase();
            shown = rows.filter(filters[mode]).filter((row) => !term || `${row.name} ${row.rep} ${row.place}`.toLowerCase().includes(term));
            const columns = [{ label: '#', num: true }, { label: 'Cliente (grupo)' }, { label: 'Representante' }, { label: `Faturamento ${year}`, num: true }, { label: `${year - 1}`, num: true },
                { label: 'Variação', num: true }, { label: 'Peso', num: true }, { label: 'R$/kg', num: true }, { label: 'Pedidos', num: true }, { label: 'Meses', num: true },
                { label: 'Última compra' }, { label: 'ABC' }, { label: 'Part.', num: true }, { label: 'Acum.', num: true }];
            drawTable(tableNode, columns, shown.map((row) => {
                const name = document.createElement('span');
                if (row.href) { const link = h('a', null, row.name, name); link.href = row.href; } else name.textContent = row.name;
                if (row.is_new) badge('info', 'novo', name).classList.add('cm-tag');
                if (row.idle) badge('warn', 'sem compra recente', name).classList.add('cm-tag');
                const abc = document.createElement('span');
                badge(row.abc === 'A' ? 'good' : row.abc === 'B' ? 'info' : 'muted', row.abc, abc);
                return {
                    cells: [String(row.rank), { content: name, sub: [row.codes.length > 1 ? `${row.codes.length} códigos` : row.codes[0], row.place].filter(Boolean).join(' · ') }, row.rep,
                        { content: money(row.value), title: moneyFull(row.value), className: 'cm-strong' }, { content: money(row.previous), title: moneyFull(row.previous) },
                        { content: signedPct(row.change), className: finite(row.change) ? (row.change >= 0 ? 'cm-good' : 'cm-bad') : '' }, tons(row.kg),
                        finite(row.price) ? N2.format(row.price) : '–', N0.format(row.orders), N0.format(row.months), row.last, { content: abc }, pct(row.share), pct(row.cumulative)],
                };
            }), { empty: 'Nenhum cliente neste filtro.' });
        }
        document.querySelectorAll('[data-cm-top]').forEach((button) => button.addEventListener('click', () => { mode = button.dataset.cmTop; render(); }));
        search.addEventListener('input', render);
        D.attach(tableNode, {
            label: (index) => (shown[index] ? shown[index].name : ''),
            table: () => ({ columns: rowColumns, rows: shown.map((row, index) => ({ ...row, __index: index })) }),
            drill: (index) => D.fetchJSON(`${config.detail_url}?grupo=${encodeURIComponent(shown[index].root)}&ano=${year}&mes=${config.month}&acumulado=1`),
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
        const table = h('table', 'mx-table mx-table-compact cm-table cm-goals', null, grid);
        const head = h('tr', null, null, h('thead', null, null, table));
        h('th', null, 'Indicador', head);
        SHORT.forEach((label) => h('th', 'is-num', label, head));
        h('th', 'is-num', 'Ano', head);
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
                if (row.locked && row.locked[index]) {
                    // Travado: a meta do orçamento, curta para caber na célula (o valor inteiro fica na dica).
                    input.disabled = true;
                    input.value = row.unit === 'money' ? money(row.budget[index]) : row.unit === 'kg' ? N0.format(row.budget[index]) : show(row.unit, row.budget[index]);
                    input.dataset.value = row.budget[index];
                    input.title = `Meta do orçamento (Metas de Vendas): ${show(row.unit, row.budget[index], true)}. Não se digita aqui.`;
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
        const erpColumns = [{ label: '' }, ...SHORT.map((label) => ({ label, num: true })), { label: 'Ano', num: true }];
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

    if (byId('cmIndicators')) initPanel();
    if (byId('cmMinutes')) initMinutes();
    if (byId('cmActionsTable')) initActions();
    if (byId('cmTopTable')) initTop();
    if (byId('cmGoalsGrid')) initGoals();
})();
