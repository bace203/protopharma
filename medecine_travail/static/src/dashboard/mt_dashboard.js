/** @odoo-module **/
// Tableau de bord de pilotage : indicateurs comparés à l'an dernier, graphiques cliquables
// et panneau de détail qui descend niveau par niveau jusqu'aux fiches.
import { Component, onMounted, onPatched, onWillStart, onWillUnmount, useRef, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { MtCardTools } from "./mt_export";
import { MtDrillPanel } from "./mt_drill_panel";
import {
    APTITUDE_COLORS, PALETTE, SERIES, TYPE_COLORS, deltaPct, drawChart, fmtMoney, fmtNumber, loadCharts, sparkPath,
} from "./mt_charts";

const { DateTime } = luxon;
const HIDDEN_KEY = "mt_dashboard_hidden";

const VIEWS = [
    { key: "overview", name: "Vue d'ensemble", icon: "fa-th-large",
      blocks: ["kpis", "journey", "monthly", "aptitude", "today", "contributions"] },
    { key: "activity", name: "Activité médicale", icon: "fa-stethoscope",
      blocks: ["kpis", "monthly", "types", "aptitude", "doctors"] },
    { key: "companies", name: "Entreprises & cotisations", icon: "fa-building",
      blocks: ["kpis", "journey", "companies", "sectors", "risks", "contributions"] },
];
const BLOCKS = {
    kpis: "Indicateurs clés",
    journey: "Suivi des salariés",
    monthly: "Visites mois par mois",
    aptitude: "Avis d'aptitude",
    today: "Visites du jour",
    contributions: "Cotisations",
    types: "Types de visite",
    doctors: "Activité par médecin",
    companies: "Entreprises à relancer",
    sectors: "Salariés par secteur",
    risks: "Risques professionnels",
};
const PRESETS = [
    { key: "month", name: "Ce mois" },
    { key: "quarter", name: "3 mois" },
    { key: "year", name: "Année" },
    { key: "rolling", name: "12 mois" },
];
const CONTRIBUTION_COLORS = { paid: PALETTE.green, called: PALETTE.yellow, draft: PALETTE.neutral };

function readHidden() {
    try {
        const value = JSON.parse(window.localStorage.getItem(HIDDEN_KEY) || "[]");
        return Array.isArray(value) ? value : [];
    } catch {
        return [];
    }
}

export class MtDashboard extends Component {
    static template = "medecine_travail.Dashboard";
    static components = { MtCardTools, MtDrillPanel };
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.views = VIEWS;
        this.blockNames = BLOCKS;
        this.presets = PRESETS;
        this.typeColors = TYPE_COLORS;
        this.aptitudeColors = APTITUDE_COLORS;
        this.canvas = {
            monthly: useRef("monthly"), aptitude: useRef("aptitude"),
            sectors: useRef("sectors"), contrib: useRef("contrib"),
        };
        this.charts = {};
        this.drawn = {};
        this.version = 0;
        this.state = useState({
            loading: true, data: null, filters: null,
            centerId: false, doctorId: false, preset: "year", dateFrom: "", dateTo: "",
            view: "overview", hidden: readHidden(), custom: false, drill: null,
        });
        this.onResize = () => Object.values(this.charts).forEach((c) => c && c.resize());
        this.onOutside = (ev) => {
            if (this.state.custom && !ev.target.closest(".mt-custom")) {
                this.state.custom = false;
            }
        };
        onWillStart(async () => {
            const [filters] = await Promise.all([this.orm.call("mt.dashboard", "get_filters", []), loadCharts()]);
            this.state.filters = filters;
            this.state.doctorId = filters.default_doctor_id || false;
            this.applyPreset("year", false);
            await this.load();
        });
        onMounted(() => {
            window.addEventListener("resize", this.onResize);
            document.addEventListener("click", this.onOutside, true);
            this.draw();
        });
        onPatched(() => this.draw());
        onWillUnmount(() => {
            window.removeEventListener("resize", this.onResize);
            document.removeEventListener("click", this.onOutside, true);
            Object.values(this.charts).forEach((c) => c && c.destroy());
        });
    }

    // ------------------------------------------------------------------
    // Filtres et chargement
    // ------------------------------------------------------------------
    get filterParams() {
        return {
            center_id: this.state.centerId || false,
            doctor_id: this.state.doctorId || false,
            date_from: this.state.dateFrom || false,
            date_to: this.state.dateTo || false,
        };
    }

    applyPreset(key, reload = true) {
        const today = DateTime.now().startOf("day");
        const from = {
            month: today.startOf("month"),
            quarter: today.startOf("month").minus({ months: 2 }),
            year: today.startOf("year"),
            rolling: today.minus({ years: 1 }).plus({ days: 1 }),
        }[key];
        this.state.preset = key;
        this.state.dateFrom = from.toISODate();
        this.state.dateTo = today.toISODate();
        if (reload) {
            return this.load();
        }
    }

    async load() {
        this.state.loading = true;
        try {
            this.state.data = await this.orm.call("mt.dashboard", "get_dashboard", [], this.filterParams);
            this.version++;
            // les dates sont recalées par le serveur (période inversée, vide…)
            this.state.dateFrom = this.state.data.scope.date_from;
            this.state.dateTo = this.state.data.scope.date_to;
        } finally {
            this.state.loading = false;
        }
    }

    onCenter(ev) {
        this.state.centerId = parseInt(ev.target.value) || false;
        return this.load();
    }
    onDoctor(ev) {
        this.state.doctorId = parseInt(ev.target.value) || false;
        return this.load();
    }
    onDate(field, ev) {
        if (!ev.target.value) {
            return;
        }
        this.state[field] = ev.target.value;
        this.state.preset = false;
        return this.load();
    }

    // ------------------------------------------------------------------
    // Vues et personnalisation
    // ------------------------------------------------------------------
    setView(key) {
        this.state.view = key;
    }
    get currentView() {
        return VIEWS.find((v) => v.key === this.state.view);
    }
    show(block) {
        return this.currentView.blocks.includes(block) && !this.state.hidden.includes(block);
    }
    toggleBlock(block) {
        const hidden = this.state.hidden;
        const index = hidden.indexOf(block);
        if (index >= 0) {
            hidden.splice(index, 1);
        } else {
            hidden.push(block);
        }
        window.localStorage.setItem(HIDDEN_KEY, JSON.stringify([...hidden]));
    }
    resetBlocks() {
        this.state.hidden.splice(0);
        window.localStorage.removeItem(HIDDEN_KEY);
    }
    get visibleCount() {
        return this.currentView.blocks.filter((b) => !this.state.hidden.includes(b)).length;
    }

    // ------------------------------------------------------------------
    // Mise en forme
    // ------------------------------------------------------------------
    num(value, digits = 0) {
        return fmtNumber(value, digits);
    }
    money(value) {
        return fmtMoney(value, this.state.data.currency);
    }
    pct(value) {
        return `${fmtNumber(value, 1)} %`;
    }
    share(part, total) {
        return total ? Math.round((100 * part) / total) : 0;
    }
    maxOf(rows, key = "count") {
        return Math.max(1, ...rows.map((r) => r[key] || 0));
    }
    formatDate(value) {
        return value ? DateTime.fromISO(value).setLocale("fr").toFormat("dd/MM/yyyy") : "";
    }
    formatTime(value) {
        return value ? deserializeDateTime(value).toFormat("HH:mm") : "";
    }
    get periodLabel() {
        const s = this.state.data.scope;
        return `${this.formatDate(s.date_from)} → ${this.formatDate(s.date_to)}`;
    }
    get n1Label() {
        const s = this.state.data.scope;
        return `${this.formatDate(s.n1_from)} → ${this.formatDate(s.n1_to)}`;
    }

    /** Pastille d'évolution : volume en %, taux en points. lowerIsBetter inverse les couleurs. */
    delta(current, previous, { points = false, lowerIsBetter = false, base = previous } = {}) {
        if (!base) {
            return { label: "nouveau", tone: "none", icon: "" };
        }
        const value = points ? Math.round((current - previous) * 10) / 10 : deltaPct(current, previous);
        if (!value) {
            return { label: points ? "= 0 pt" : "= 0 %", tone: "mid", icon: "fa-minus" };
        }
        const good = lowerIsBetter ? value < 0 : value > 0;
        const unit = points ? " pt" : " %";
        return {
            label: `${value > 0 ? "+" : ""}${fmtNumber(value, points ? 1 : value % 1 ? 1 : 0)}${unit}`,
            tone: good ? "up" : "down",
            icon: value > 0 ? "fa-arrow-up" : "fa-arrow-down",
        };
    }

    get tiles() {
        const k = this.state.data.kpis;
        const m = this.state.data.monthly;
        const c = this.state.data.contributions;
        return [
            {
                key: "done", icon: "fa-stethoscope", tone: "blue", label: "Visites réalisées",
                value: this.num(k.done), delta: this.delta(k.done, k.done_n1),
                sub: `${this.num(k.absent)} absences · ${this.num(k.next_7_days)} RDV à 7 jours`,
                spark: sparkPath(m.map((r) => r.done)),
                drill: ["visits", "Visites réalisées", { state: "done" }],
            },
            {
                key: "fit", icon: "fa-check-circle", tone: "green", label: "Taux d'aptitude",
                value: this.pct(k.fit_rate),
                delta: this.delta(k.fit_rate, k.fit_rate_n1, { points: true, base: k.judged_n1 }),
                sub: `${this.num(k.reserve)} avec réserves · ${this.num(k.unfit)} inaptitudes`,
                drill: ["visits", "Avis d'aptitude", { state: "done" }],
            },
            {
                key: "absence", icon: "fa-user-times", tone: "red", label: "Taux d'absence",
                value: this.pct(k.absence_rate),
                delta: this.delta(k.absence_rate, k.absence_rate_n1,
                                  { points: true, lowerIsBetter: true, base: k.done_n1 + k.absent_n1 }),
                sub: `${this.num(k.absent)} convoqués absents`,
                spark: sparkPath(m.map((r) => (r.done + r.absent ? r.absent / (r.done + r.absent) : 0))),
                drill: ["visits", "Absences", { state: "absent" }],
            },
            {
                key: "late", icon: "fa-exclamation-triangle", tone: "orange", label: "Suivis en retard",
                value: this.num(k.late), delta: null,
                sub: `${this.num(k.late_unplanned)} sans RDV · ${this.num(k.soon)} échéances sous 30 j`,
                drill: ["workers", "Salariés en retard de visite", { stage: "late_all" }],
            },
            {
                key: "to_plan", icon: "fa-calendar-plus-o", tone: "yellow", label: "Visites à planifier",
                value: this.num(k.to_plan), delta: null,
                sub: `${this.num(k.workers)} salariés suivis · ${this.num(k.members)} adhérents`,
                drill: ["visits", "Visites à planifier", { state: "to_plan" }],
            },
            {
                key: "contrib", icon: "fa-money", tone: "teal", label: `Cotisations ${c.year} encaissées`,
                value: this.pct(c.rate), delta: null,
                sub: `${this.money(c.collected)} sur ${this.money(c.expected)}`,
                drill: ["contributions", `Cotisations ${c.year}`, {}],
            },
        ];
    }

    // ------------------------------------------------------------------
    // Détail au clic
    // ------------------------------------------------------------------
    openDrill(kind, title, extra = {}) {
        this.state.drill = { kind, title, extra, key: Date.now() };
    }
    closeDrill() {
        this.state.drill = null;
    }
    openTile(tile) {
        this.openDrill(...tile.drill);
    }
    monthlyClick(index, datasetIndex) {
        const row = this.state.data.monthly[index];
        if (datasetIndex === 2) {
            const [year, month] = row.key.split("-");
            this.openDrill("visits", `Visites réalisées · ${row.label} (an dernier)`,
                           { month: `${parseInt(year) - 1}-${month}`, state: "done" });
        } else {
            const absent = datasetIndex === 1;
            this.openDrill("visits", `${absent ? "Absences" : "Visites réalisées"} · ${row.label}`,
                           { month: row.key, state: absent ? "absent" : "done" });
        }
    }

    // ------------------------------------------------------------------
    // Raccourcis
    // ------------------------------------------------------------------
    openPlanning() {
        return this.action.doAction("medecine_travail.action_mt_planning_board");
    }
    newVisit() {
        return this.action.doAction({
            type: "ir.actions.act_window", res_model: "mt.visit", views: [[false, "form"]], target: "current",
        });
    }
    openVisit(id) {
        return this.action.doAction({
            type: "ir.actions.act_window", res_model: "mt.visit", res_id: id, views: [[false, "form"]],
        });
    }

    // ------------------------------------------------------------------
    // Export Excel des blocs
    // ------------------------------------------------------------------
    sheet(name, columns, rows) {
        return { name, columns, rows };
    }
    exportOf(block) {
        const d = this.state.data;
        const filters = () => this.filterParams;
        const make = (display, detail) => ({ display, detail, filters });
        switch (block) {
            case "kpis":
                return make(() => [this.sheet("Indicateurs", ["Indicateur", "Période", "An dernier"], [
                    ["Visites réalisées", d.kpis.done, d.kpis.done_n1],
                    ["Absences", d.kpis.absent, d.kpis.absent_n1],
                    ["Taux d'absence (%)", d.kpis.absence_rate, d.kpis.absence_rate_n1],
                    ["Taux d'aptitude (%)", d.kpis.fit_rate, d.kpis.fit_rate_n1],
                    ["Salariés en retard", d.kpis.late, ""],
                    ["Visites à planifier", d.kpis.to_plan, ""],
                    ["RDV dans les 7 jours", d.kpis.next_7_days, ""],
                    ["Salariés suivis", d.kpis.workers, ""],
                    ["Entreprises adhérentes", d.kpis.members, ""],
                    [`Cotisations ${d.contributions.year} encaissées (%)`, d.contributions.rate, ""],
                ])], () => ({ kind: "visits", extra: { state: "done" } }));
            case "monthly":
                return make(() => [this.sheet("Visites par mois", ["Mois", "Réalisées", "Absences", "Réalisées an dernier"],
                    d.monthly.map((r) => [r.label, r.done, r.absent, r.done_n1]))],
                () => ({ kind: "visits", extra: { state: "closed" } }));
            case "aptitude":
                return make(() => [this.sheet("Aptitude", ["Avis", "Visites"], d.aptitude.map((r) => [r.name, r.count]))],
                    () => ({ kind: "visits", extra: { state: "done" } }));
            case "types":
                return make(() => [this.sheet("Types de visite", ["Type", "Visites"], d.by_type.map((r) => [r.name, r.count]))],
                    () => ({ kind: "visits", extra: { state: "activity" } }));
            case "doctors":
                return make(() => [this.sheet("Médecins",
                    ["Médecin", "Réalisées", "Absences", "Taux d'absence (%)", "Taux d'aptitude (%)", "RDV à 7 jours", "Salariés en retard"],
                    d.doctors.map((r) => [r.name, r.done, r.absent, r.absence_rate, r.fit_rate, r.next_7_days, r.late_workers]))],
                () => ({ kind: "visits", extra: { state: "activity" } }));
            case "journey":
                return make(() => [this.sheet("Suivi des salariés", ["Situation", "Salariés", "Part (%)"],
                    d.journey.stages.map((s) => [s.name, s.count, s.share]))],
                () => ({ kind: "workers", extra: {} }));
            case "companies":
                return make(() => [this.sheet("Entreprises", ["Entreprise", "En retard", "Salariés", "Part en retard (%)"],
                    d.companies.map((r) => [r.name, r.late, r.workers, r.share]))],
                () => ({ kind: "workers", extra: { stage: "late_all" } }));
            case "sectors":
                return make(() => [this.sheet("Secteurs", ["Secteur", "Salariés"], d.sectors.map((r) => [r.name, r.count]))],
                    () => ({ kind: "workers", extra: {} }));
            case "risks":
                return make(() => [this.sheet("Risques", ["Risque", "Salariés exposés"], d.risks.map((r) => [r.name, r.count]))],
                    () => ({ kind: "workers", extra: {} }));
            case "contributions":
                return make(() => [this.sheet(`Cotisations ${d.contributions.year}`, ["Statut", `Montant (${d.currency})`],
                    [...d.contributions.by_state.map((r) => [r.name, r.amount]),
                     ["Total appelé", d.contributions.expected],
                     ["En retard de paiement", d.contributions.overdue_amount]])],
                () => ({ kind: "contributions", extra: {} }));
            case "today":
                return make(() => [this.sheet("Visites du jour", ["Heure", "Salarié", "Entreprise", "Type", "Médecin", "Statut"],
                    d.today_visits.map((v) => [this.formatTime(v.start), v.worker, v.employer, v.type_label, v.doctor, v.state_label]))],
                () => ({ kind: "visits", extra: { day: d.today, state: "activity" } }));
        }
    }

    // ------------------------------------------------------------------
    // Graphiques
    // ------------------------------------------------------------------
    drawOne(key, build) {
        const el = this.canvas[key].el;
        const seen = this.drawn[key];
        if (!el) {
            if (this.charts[key]) {
                this.charts[key].destroy();
                this.charts[key] = null;
            }
            this.drawn[key] = null;
            return;
        }
        if (seen && seen.el === el && seen.version === this.version) {
            return;
        }
        this.charts[key] = drawChart(el, this.charts[key], build());
        this.drawn[key] = { el, version: this.version };
    }

    draw() {
        const d = this.state.data;
        if (!d) {
            return;
        }
        this.drawOne("monthly", () => ({
            type: "bar",
            labels: d.monthly.map((r) => r.label),
            datasets: [
                { label: "Réalisées", data: d.monthly.map((r) => r.done), backgroundColor: PALETTE.blue, order: 2 },
                { label: "Absences", data: d.monthly.map((r) => r.absent), backgroundColor: PALETTE.red, order: 3 },
                { type: "line", label: "Réalisées an dernier", data: d.monthly.map((r) => r.done_n1),
                  borderColor: PALETTE.neutral, backgroundColor: PALETTE.neutral, borderDash: [5, 4], order: 1 },
            ],
            onClick: (i, ds) => this.monthlyClick(i, ds),
        }));
        this.drawOne("aptitude", () => ({
            type: "doughnut",
            labels: d.aptitude.map((r) => r.name),
            datasets: [{ data: d.aptitude.map((r) => r.count), borderWidth: 2,
                         backgroundColor: d.aptitude.map((r) => APTITUDE_COLORS[r.key]) }],
            onClick: (i) => this.openDrill("visits", `Avis : ${d.aptitude[i].name}`,
                                           { state: "done", aptitude: d.aptitude[i].key }),
        }));
        this.drawOne("sectors", () => ({
            type: "bar", horizontal: true,
            labels: d.sectors.map((r) => r.name),
            datasets: [{ label: "Salariés", data: d.sectors.map((r) => r.count),
                         backgroundColor: d.sectors.map((_r, i) => SERIES[i % SERIES.length]) }],
            onClick: (i) => this.openDrill("workers", `Secteur : ${d.sectors[i].name}`, { sector: d.sectors[i].key }),
        }));
        const contrib = d.contributions.by_state;
        this.drawOne("contrib", () => ({
            type: "doughnut",
            labels: contrib.map((r) => r.name),
            datasets: [{ data: contrib.map((r) => r.amount), borderWidth: 2,
                         backgroundColor: contrib.map((r) => CONTRIBUTION_COLORS[r.key] || PALETTE.neutral) }],
            onClick: (i) => this.openDrill("contributions", `Cotisations ${d.contributions.year} · ${contrib[i].name}`,
                                           { state: contrib[i].key }),
        }));
    }
}

registry.category("actions").add("mt_dashboard", MtDashboard);
