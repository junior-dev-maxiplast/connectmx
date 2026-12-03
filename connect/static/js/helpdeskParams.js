/* Telas de parâmetros do Helpdesk (tiqueue/portal_params_base.html).

   - Filtros da tabela na hora, sem recarregar: busca, abas de situação e listas.
     O estado fica no sessionStorage, então salvar um registro (que recarrega a
     página) volta para a mesma lista filtrada.
   - Gaveta lateral para cadastrar e editar. "Novo" abre na hora; editar vem do
     servidor (?edit=…) já preenchido, e a gaveta abre sozinha.
   - Linha clicável abre a edição; o registro recém-salvo pisca na lista. */
(function () {
    "use strict";

    function storeKey(id) { return "hp:" + window.location.pathname + ":" + id; }
    function readState(id) {
        try { return JSON.parse(window.sessionStorage.getItem(storeKey(id)) || "null"); } catch (error) { return null; }
    }
    function writeState(id, value) {
        try { window.sessionStorage.setItem(storeKey(id), JSON.stringify(value)); } catch (error) { /* modo privado */ }
    }
    function normalize(text) {
        return String(text || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
    }
    function plural(count, one, many) { return count + " " + (count === 1 ? one : many); }

    var focusId = new URLSearchParams(window.location.search).get("foco");

    /* ------------------------------------------------------------ abas de visão -- */
    document.querySelectorAll("[data-hp-views]").forEach(function (nav) {
        var key = "view:" + nav.getAttribute("data-hp-views");
        var buttons = Array.prototype.slice.call(nav.querySelectorAll("[data-hp-view]"));
        if (!buttons.length) return;

        function show(name) {
            var found = buttons.some(function (button) { return button.getAttribute("data-hp-view") === name; });
            if (!found) name = buttons[0].getAttribute("data-hp-view");
            buttons.forEach(function (button) {
                var on = button.getAttribute("data-hp-view") === name;
                button.classList.toggle("is-active", on);
                button.setAttribute("aria-selected", on ? "true" : "false");
                var panel = document.getElementById(button.getAttribute("aria-controls"));
                if (panel) panel.hidden = !on;
            });
            writeState(key, name);
        }

        buttons.forEach(function (button) {
            button.addEventListener("click", function () { show(button.getAttribute("data-hp-view")); });
        });
        show(nav.getAttribute("data-initial") || readState(key) || buttons[0].getAttribute("data-hp-view"));
    });

    /* ----------------------------------------------------------------- filtros -- */
    document.querySelectorAll("[data-hp-list]").forEach(function (list) {
        var id = list.getAttribute("data-hp-list");
        var rows = Array.prototype.slice.call(list.querySelectorAll("tbody tr[data-hp-row]"));
        var search = list.querySelector("[data-hp-search]");
        var tabs = Array.prototype.slice.call(list.querySelectorAll("[data-hp-status]"));
        var selects = Array.prototype.slice.call(list.querySelectorAll("select[data-hp-filter]"));
        var counter = list.querySelector("[data-hp-count]");
        var emptyRow = list.querySelector("[data-hp-empty]");
        var defaults = { q: "", status: "", filters: {} };
        var state = Object.assign({}, defaults, readState(id) || {});
        state.filters = Object.assign({}, state.filters || {});

        rows.forEach(function (row) {
            row._hpSearch = normalize(row.getAttribute("data-search") || row.textContent);
        });

        function matches(row, ignoreStatus) {
            if (state.q && row._hpSearch.indexOf(normalize(state.q)) === -1) return false;
            if (!ignoreStatus && state.status && row.getAttribute("data-status") !== state.status) return false;
            return Object.keys(state.filters).every(function (key) {
                var wanted = state.filters[key];
                if (!wanted) return true;
                return (row.getAttribute("data-f-" + key) || "").split("|").indexOf(wanted) !== -1;
            });
        }

        function apply() {
            var shown = 0;
            rows.forEach(function (row) {
                var visible = matches(row, false);
                row.hidden = !visible;
                if (visible) shown += 1;
            });
            tabs.forEach(function (tab) {
                var value = tab.getAttribute("data-hp-status");
                var active = value === state.status;
                tab.classList.toggle("is-active", active);
                tab.setAttribute("aria-selected", active ? "true" : "false");
                var badge = tab.querySelector("span");
                if (badge) {
                    badge.textContent = rows.filter(function (row) {
                        return matches(row, true) && (!value || row.getAttribute("data-status") === value);
                    }).length;
                }
            });
            if (counter) {
                counter.textContent = shown === rows.length
                    ? plural(rows.length, "registro", "registros")
                    : shown + " de " + rows.length;
            }
            if (emptyRow) emptyRow.hidden = shown !== 0;
            writeState(id, state);
        }

        /* O registro recém-salvo precisa aparecer, mesmo que o filtro o escondesse. */
        var focusRow = focusId ? rows.filter(function (row) { return row.getAttribute("data-id") === focusId; })[0] : null;
        if (focusRow && !matches(focusRow, false)) {
            state = { q: "", status: "", filters: {} };
        }

        if (search) {
            search.value = state.q;
            search.addEventListener("input", function () {
                state.q = search.value.trim();
                apply();
            });
        }
        tabs.forEach(function (tab) {
            tab.addEventListener("click", function () {
                state.status = tab.getAttribute("data-hp-status");
                apply();
            });
        });
        selects.forEach(function (select) {
            var key = select.getAttribute("data-hp-filter");
            var saved = state.filters[key];
            var exists = Array.prototype.some.call(select.options, function (option) { return option.value === saved; });
            if (saved && exists) select.value = saved;
            state.filters[key] = select.value;
            select.addEventListener("change", function () {
                state.filters[key] = select.value;
                apply();
            });
        });
        apply();

        if (focusRow) {
            focusRow.classList.add("is-flash");
            focusRow.scrollIntoView({ block: "center" });
        }
    });

    /* Tira o ?foco= e os avisos da URL: recarregar a página não repete o destaque. */
    if (focusId || /[?&][a-z_]+_(created|updated|toggled)=1/.test(window.location.search)) {
        var cleanParams = new URLSearchParams(window.location.search);
        Array.from(cleanParams.keys()).forEach(function (key) {
            if (key === "foco" || /_(created|updated|toggled)$/.test(key)) cleanParams.delete(key);
        });
        var cleanQuery = cleanParams.toString();
        window.history.replaceState(null, "", window.location.pathname + (cleanQuery ? "?" + cleanQuery : ""));
    }

    /* ----------------------------------------------------------------- gaveta -- */
    var backdrop = document.querySelector("[data-hp-backdrop]");
    var openDrawer = null;
    var lastTrigger = null;

    function focusFirstField(drawer) {
        var target = drawer.querySelector(
            "[data-hp-autofocus], .hd-field-error ~ input, .hd-field input:not([type=hidden]):not([disabled]):not([type=checkbox]), .hd-field select:not([disabled]), .hd-field textarea"
        );
        if (target) target.focus({ preventScroll: true });
    }

    function open(drawer, trigger) {
        if (!drawer || !backdrop) return;
        if (openDrawer && openDrawer !== drawer) close(openDrawer, true);
        lastTrigger = trigger || document.activeElement;
        openDrawer = drawer;
        drawer.hidden = false;
        backdrop.hidden = false;
        document.documentElement.classList.add("hp-lock");
        window.requestAnimationFrame(function () {
            drawer.classList.add("is-open");
            backdrop.classList.add("is-open");
            focusFirstField(drawer);
        });
    }

    function close(drawer, silent) {
        if (!drawer) return;
        drawer.classList.remove("is-open");
        if (backdrop) backdrop.classList.remove("is-open");
        document.documentElement.classList.remove("hp-lock");
        window.setTimeout(function () {
            if (drawer.classList.contains("is-open")) return;
            drawer.hidden = true;
            if (backdrop && !openDrawer) backdrop.hidden = true;
        }, 220);
        openDrawer = null;
        /* A edição veio do servidor (?edit=…): sai da URL, para recarregar não reabrir. */
        var clean = drawer.getAttribute("data-clean-url");
        if (clean) window.history.replaceState(null, "", clean);
        document.querySelectorAll("tr.is-editing").forEach(function (row) { row.classList.remove("is-editing"); });
        if (!silent && lastTrigger && lastTrigger.focus) lastTrigger.focus({ preventScroll: true });
    }

    document.addEventListener("click", function (event) {
        var opener = event.target.closest("[data-hp-open]");
        if (opener) {
            var drawer = document.getElementById(opener.getAttribute("data-hp-open"));
            /* Gaveta em modo edição: o link leva a um formulário limpo vindo do servidor. */
            if (drawer && drawer.getAttribute("data-mode") !== "edit") {
                event.preventDefault();
                open(drawer, opener);
            }
            return;
        }
        if (event.target.closest("[data-hp-close]") || event.target === backdrop) {
            event.preventDefault();
            close(openDrawer);
            return;
        }
        /* Linha da tabela: abre a edição, a não ser que o clique tenha sido num botão dela. */
        var row = event.target.closest("tr[data-href]");
        if (row && !event.target.closest("a, button, form, input, select, label, textarea")) {
            window.location.href = row.getAttribute("data-href");
        }
    });

    document.addEventListener("keydown", function (event) {
        if (event.key === "Escape" && openDrawer) {
            event.preventDefault();
            close(openDrawer);
            return;
        }
        if (event.key === "Enter" && event.target.matches && event.target.matches("tr[data-href]")) {
            window.location.href = event.target.getAttribute("data-href");
        }
    });

    var autoOpen = document.querySelector(".hp-drawer[data-open]");
    if (autoOpen) open(autoOpen);

    /* Confirmação antes de ações que afetam outros registros (ex.: desativar setor). */
    document.addEventListener("submit", function (event) {
        var form = event.target;
        var message = form.getAttribute("data-hp-confirm");
        if (message && !window.confirm(message)) {
            event.preventDefault();
            return;
        }
        var submit = form.querySelector("[type=submit][data-busy-label]");
        if (submit) {
            submit.disabled = true;
            submit.textContent = submit.getAttribute("data-busy-label");
        }
    });

    /* ------------------------------------------------ grupo filtra os tipos -- */
    document.querySelectorAll(".hp-drawer form").forEach(function (form) {
        var group = form.querySelector('select[name$="task_group"]');
        var type = form.querySelector('select[name$="task_type"]');
        if (!group || !type) return;
        function sync() {
            var groupId = group.value;
            Array.prototype.forEach.call(type.options, function (option) {
                var optionGroup = option.getAttribute("data-group-id");
                option.hidden = Boolean(groupId && optionGroup && optionGroup !== groupId);
            });
            var selected = type.options[type.selectedIndex];
            if (selected && selected.hidden) type.value = "";
        }
        group.addEventListener("change", sync);
        sync();
    });

    /* ------------------------------------------- minutos lidos como horas/dias -- */
    function minutesLabel(value) {
        var minutes = parseInt(value, 10);
        if (!minutes || minutes < 1) return "";
        var days = Math.floor(minutes / 1440);
        var hours = Math.floor((minutes % 1440) / 60);
        var rest = minutes % 60;
        var parts = [];
        if (days) parts.push(days + " d");
        if (hours) parts.push(hours + " h");
        if (rest) parts.push(rest + " min");
        return "= " + parts.join(" ");
    }
    /* Prazos em minutos (SLA): mostra ao lado quanto isso dá em horas e dias. */
    document.querySelectorAll('.hp-drawer input[type="number"][name$="_minutes"]').forEach(function (input) {
        var label = document.createElement("small");
        label.className = "hp-help";
        label.setAttribute("aria-live", "polite");
        input.insertAdjacentElement("afterend", label);
        function sync() { label.textContent = minutesLabel(input.value); }
        input.addEventListener("input", sync);
        sync();
    });

    /* ------------------------------- campo do tipo lista pede a primeira opção -- */
    document.querySelectorAll("[data-hp-select-only]").forEach(function (wrapper) {
        var source = document.getElementById(wrapper.getAttribute("data-hp-select-only"));
        if (!source) return;
        function sync() { wrapper.hidden = source.value !== "select"; }
        source.addEventListener("change", sync);
        sync();
    });

    /* Fecha os avisos de sucesso. */
    document.addEventListener("click", function (event) {
        var dismiss = event.target.closest("[data-hp-dismiss]");
        if (dismiss) dismiss.closest(".hp-notice").remove();
    });
})();
