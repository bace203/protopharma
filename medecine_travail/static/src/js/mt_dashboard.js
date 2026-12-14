/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { deserializeDateTime } from "@web/core/l10n/dates";

const { DateTime } = luxon;

const TYPE_COLORS = {
    embauche: "#3b82f6",
    periodique: "#10b981",
    reprise: "#f59e0b",
    pre_reprise: "#8b5cf6",
    demande: "#14b8a6",
};
const APTITUDE_COLORS = {
    fit: "#10b981",
    fit_reserve: "#f59e0b",
    unfit_temp: "#ef4444",
    unfit: "#991b1b",
};

export class MtDashboard extends Component {
    static template = "medecine_travail.Dashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ data: null, loading: true });
        this.typeColors = TYPE_COLORS;
        this.aptitudeColors = APTITUDE_COLORS;
        onWillStart(() => this.load());
    }

    async load() {
        this.state.loading = true;
        this.state.data = await this.orm.call("mt.dashboard", "get_data", []);
        this.state.loading = false;
    }

    get kpis() {
        return this.state.data.kpis;
    }

    get todayLabel() {
        return DateTime.now().setLocale("fr").toFormat("cccc d LLLL yyyy");
    }

    get greeting() {
        const hour = DateTime.now().hour;
        return hour < 18 ? "Bonjour" : "Bonsoir";
    }

    maxOf(items) {
        return Math.max(1, ...items.map((item) => item.value));
    }

    pct(value, max) {
        return Math.round((100 * value) / Math.max(1, max));
    }

    sum(items) {
        return items.reduce((total, item) => total + item.value, 0);
    }

    money(value) {
        const formatted = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 }).format(value || 0);
        return `${formatted} ${this.kpis.currency}`;
    }

    formatTime(value) {
        return value ? deserializeDateTime(value).toFormat("HH:mm") : "";
    }

    formatDate(value) {
        return value ? DateTime.fromISO(value).setLocale("fr").toFormat("dd/MM/yyyy") : "";
    }

    formatAppointment(value) {
        return value ? deserializeDateTime(value).setLocale("fr").toFormat("dd/MM HH:mm") : "";
    }

    stateClass(state) {
        return {
            planned: "text-bg-info",
            in_progress: "text-bg-warning",
            done: "text-bg-success",
            absent: "text-bg-danger",
        }[state] || "text-bg-secondary";
    }

    openAction(xmlId, extra = {}) {
        return this.action.doAction(xmlId, { additionalContext: extra.context || {}, ...extra.options });
    }

    openWindow(name, resModel, domain, views = [[false, "list"], [false, "form"]], context = {}) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            name,
            res_model: resModel,
            domain,
            views,
            context,
        });
    }

    openMembers() {
        this.openAction("medecine_travail.action_mt_member");
    }
    openWorkers() {
        this.openAction("medecine_travail.action_mt_worker");
    }
    openLateWorkers() {
        this.openAction("medecine_travail.action_mt_worker", { context: { search_default_filter_late: 1 } });
    }
    openToPlan() {
        this.openAction("medecine_travail.action_mt_planning_board");
    }
    openTodayVisits() {
        this.openAction("medecine_travail.action_mt_visit", { context: { search_default_filter_today: 1 } });
    }
    openWeek() {
        this.openAction("medecine_travail.action_mt_planning_board");
    }
    openDoneVisits() {
        this.openAction("medecine_travail.action_mt_visit_analysis");
    }
    openContributions() {
        this.openAction("medecine_travail.action_mt_contribution");
    }
    openOverdueContributions() {
        this.openAction("medecine_travail.action_mt_contribution", {
            context: { search_default_filter_overdue: 1 },
        });
    }
    openVisit(id) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "mt.visit",
            res_id: id,
            views: [[false, "form"]],
        });
    }
    openWorker(id) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "mt.worker",
            res_id: id,
            views: [[false, "form"]],
        });
    }
    newVisit() {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "mt.visit",
            views: [[false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add("mt_dashboard", MtDashboard);
