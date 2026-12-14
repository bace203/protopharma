/** @odoo-module **/
import { Component, onMounted, onPatched, onWillStart, onWillUnmount, useRef, useState } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { APTITUDE_COLORS, PALETTE, SERIES, TYPE_COLORS, drawChart, fmtMoney, fmtNumber, loadCharts } from "./mt_charts";
import { downloadXlsx } from "./mt_export";

const VISIT_STATE_COLORS = { to_plan: PALETTE.neutral, planned: PALETTE.blue, in_progress: PALETTE.yellow,
                             done: PALETTE.green, absent: PALETTE.red, cancelled: "#c8c6c2" };
const CONTRIBUTION_COLORS = { paid: PALETTE.green, called: PALETTE.yellow, draft: PALETTE.neutral,
                              cancelled: "#c8c6c2" };

/**
 * Panneau latéral ouvert par un clic sur un chiffre : le niveau de détail suivant en graphiques.
 * Un clic sur une barre ou une part descend d'un niveau ; le fil d'Ariane permet de remonter.
 */
export class MtDrillPanel extends Component {
    static template = "medecine_travail.DrillPanel";
    static props = {
        kind: String,
        title: String,
        extra: { type: Object, optional: true },
        filters: Object,
        onClose: Function,
    };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.refs = { a: useRef("a"), b: useRef("b"), c: useRef("c"), d: useRef("d"), e: useRef("e") };
        this.charts = {};
        this.drawn = null;
        this.state = useState({
            loading: true, exporting: false, data: null,
            trail: [{ title: this.props.title, extra: this.props.extra || {} }],
        });
        this.onKey = (ev) => ev.key === "Escape" && this.props.onClose();
        onWillStart(async () => {
            await loadCharts();
            await this.load();
        });
        onMounted(() => {
            document.addEventListener("keydown", this.onKey);
            this.draw();
        });
        onPatched(() => this.draw());
        onWillUnmount(() => {
            document.removeEventListener("keydown", this.onKey);
            Object.values(this.charts).forEach((c) => c && c.destroy());
        });
    }

    get level() {
        return this.state.trail[this.state.trail.length - 1];
    }
    get params() {
        return { ...this.props.filters, extra: this.level.extra };
    }
    /** Un axe déjà choisi dans le fil d'Ariane n'est plus proposé en graphique. */
    has(key) {
        return Boolean(this.level.extra[key]);
    }
    async load() {
        this.state.loading = true;
        this.state.data = await this.orm.call("mt.dashboard", "get_drill", [this.props.kind], this.params);
        this.state.loading = false;
    }
    async refine(title, patch) {
        this.state.trail.push({ title, extra: { ...this.level.extra, ...patch } });
        await this.load();
    }
    async goTo(index) {
        this.state.trail.splice(index + 1);
        await this.load();
    }
    num(v, d = 0) {
        return fmtNumber(v, d);
    }
    money(v) {
        return fmtMoney(v, this.state.data?.currency || "");
    }
    get unit() {
        return { visits: "visites", workers: "salariés", contributions: "cotisations" }[this.props.kind];
    }

    async seeList() {
        const action = await this.orm.call("mt.dashboard", "get_drill_action", [this.props.kind], {
            ...this.params,
            title: this.state.trail.map((s) => s.title).join(" › "),
        });
        this.props.onClose();
        await this.action.doAction(action);
    }
    async exportList() {
        this.state.exporting = true;
        try {
            downloadXlsx(await this.orm.call("mt.dashboard", "export_detail", [this.props.kind], {
                ...this.params, title: this.level.title,
            }));
        } catch (error) {
            this.notification.add(error?.data?.message || error.message || "Export impossible.", { type: "danger" });
        } finally {
            this.state.exporting = false;
        }
    }

    draw() {
        const d = this.state.data;
        if (!d || this.state.loading) {
            return;
        }
        // on ne redessine que si les données ou les zones de dessin ont changé
        const canvases = Object.values(this.refs).map((r) => r.el);
        if (this.drawn && this.drawn.data === d && this.drawn.canvases.every((c, i) => c === canvases[i])) {
            return;
        }
        this.drawn = { data: d, canvases };
        const R = this.refs;
        const C = this.charts;
        const hbar = (ref, key, rows, color, label, onClick) => {
            C[key] = drawChart(ref.el, C[key], {
                type: "bar", horizontal: true, labels: rows.map((r) => r.name),
                datasets: [{ label, data: rows.map((r) => r.count ?? r.amount), backgroundColor: color }],
                onClick,
            });
        };
        const ring = (ref, key, rows, colors, onClick, value = "count") => {
            C[key] = drawChart(ref.el, C[key], {
                type: "doughnut", labels: rows.map((r) => r.name),
                datasets: [{ data: rows.map((r) => r[value]), borderWidth: 2,
                             backgroundColor: rows.map((r, i) => colors[r.key] || SERIES[i % SERIES.length]) }],
                onClick,
            });
        };
        if (d.kind === "visits") {
            hbar(R.a, "a", d.by_doctor, PALETTE.blue, "Visites",
                 (i) => this.refine(d.by_doctor[i].name, { doctor_id: d.by_doctor[i].id }));
            if (d.aptitude.length) {
                ring(R.b, "b", d.aptitude, APTITUDE_COLORS,
                     (i) => this.refine(d.aptitude[i].name, { aptitude: d.aptitude[i].key }));
            } else {
                ring(R.b, "b", d.by_state, VISIT_STATE_COLORS);
            }
            C.c = drawChart(R.c.el, C.c, {
                type: "bar", labels: d.by_weekday.map((w) => w.name),
                datasets: [{ label: "Visites", data: d.by_weekday.map((w) => w.count), backgroundColor: PALETTE.orange }],
            });
            hbar(R.d, "d", d.by_company, PALETTE.green, "Visites",
                 (i) => this.refine(d.by_company[i].name, { employer_id: d.by_company[i].id }));
            ring(R.e, "e", d.by_type, TYPE_COLORS,
                 (i) => this.refine(d.by_type[i].name, { visit_type: d.by_type[i].key }));
        } else if (d.kind === "workers") {
            hbar(R.a, "a", d.by_company, PALETTE.blue, "Salariés",
                 (i) => this.refine(d.by_company[i].name, { employer_id: d.by_company[i].id }));
            hbar(R.b, "b", d.by_delay, PALETTE.orange, "Salariés");
            ring(R.c, "c", d.by_sector, {},
                 (i) => this.refine(d.by_sector[i].name, { sector: d.by_sector[i].key }));
            hbar(R.d, "d", d.by_risk, PALETTE.yellow, "Salariés exposés",
                 (i) => this.refine(d.by_risk[i].name, { risk_id: d.by_risk[i].id }));
        } else {
            ring(R.a, "a", d.by_state, CONTRIBUTION_COLORS,
                 (i) => this.refine(d.by_state[i].name, { state: d.by_state[i].key }), "amount");
            hbar(R.b, "b", d.by_company, PALETTE.orange, "Reste à encaisser",
                 (i) => this.refine(d.by_company[i].name, { employer_id: d.by_company[i].id }));
            hbar(R.c, "c", d.by_center, PALETTE.blue, "Montant");
        }
    }
}
