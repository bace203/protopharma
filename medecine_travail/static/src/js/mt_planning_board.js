/** @odoo-module **/

import { Component, onWillStart, onMounted, onWillUnmount, useRef, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { deserializeDateTime, serializeDateTime } from "@web/core/l10n/dates";

const { DateTime } = luxon;

export const HOUR_PX = 64;
const SNAP_MINUTES = 15;
const WORK_DAYS = 5; // lundi → vendredi
const DOCTOR_COLORS = ["#6366f1", "#0ea5e9", "#f97316", "#22c55e", "#ec4899", "#a855f7", "#eab308", "#14b8a6"];
export const TYPE_COLORS = {
    embauche: "#3b82f6",
    periodique: "#10b981",
    reprise: "#f59e0b",
    pre_reprise: "#8b5cf6",
    demande: "#14b8a6",
};
const TYPE_LABELS = {
    embauche: "Embauche",
    periodique: "Périodique",
    reprise: "Reprise",
    pre_reprise: "Pré-reprise",
    demande: "À la demande",
};

/**
 * Répartit les visites d'une journée en colonnes quand elles se chevauchent
 * (utile en vue « Tous les médecins »).
 */
export function layoutDay(items) {
    const sorted = [...items].sort((a, b) => a.startMin - b.startMin || b.endMin - a.endMin);
    const result = [];
    let cluster = [];
    let clusterEnd = -1;
    const flush = () => {
        const lanes = [];
        for (const item of cluster) {
            let lane = lanes.findIndex((end) => end <= item.startMin);
            if (lane === -1) {
                lane = lanes.length;
                lanes.push(item.endMin);
            } else {
                lanes[lane] = item.endMin;
            }
            item.lane = lane;
        }
        for (const item of cluster) {
            item.lanes = lanes.length;
            result.push(item);
        }
        cluster = [];
    };
    for (const item of sorted) {
        if (cluster.length && item.startMin >= clusterEnd) {
            flush();
            clusterEnd = -1;
        }
        cluster.push(item);
        clusterEnd = Math.max(clusterEnd, item.endMin);
    }
    if (cluster.length) {
        flush();
    }
    return result;
}

export class MtPlanningBoard extends Component {
    static template = "medecine_travail.PlanningBoard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.gridRef = useRef("grid");
        this.typeColors = TYPE_COLORS;
        this.typeLabels = TYPE_LABELS;
        this.typeKeys = Object.keys(TYPE_LABELS);
        this.HOUR_PX = HOUR_PX;
        this.dragged = null;
        this.state = useState({
            loading: true,
            weekStart: DateTime.local().startOf("week"),
            doctorId: 0,
            centerId: 0,
            search: "",
            data: null,
            preview: null, // {dayIndex, top, height, label}
            dropDay: null,
            now: DateTime.local(),
        });
        onWillStart(() => this.load());
        onMounted(() => {
            this.scrollToMorning();
            this.timer = setInterval(() => (this.state.now = DateTime.local()), 60000);
        });
        onWillUnmount(() => clearInterval(this.timer));
    }

    // ------------------------------------------------------------------
    // Données
    // ------------------------------------------------------------------
    get weekEnd() {
        return this.state.weekStart.plus({ days: WORK_DAYS });
    }

    async load() {
        this.state.loading = true;
        const data = await this.orm.call("mt.visit", "get_planning_data", [
            serializeDateTime(this.state.weekStart),
            serializeDateTime(this.weekEnd),
            this.state.doctorId || false,
            this.state.centerId || false,
        ]);
        this.doctorColorMap = {};
        data.doctors.forEach((doctor, index) => {
            this.doctorColorMap[doctor.id] = DOCTOR_COLORS[index % DOCTOR_COLORS.length];
        });
        this.state.data = data;
        this.state.loading = false;
    }

    scrollToMorning() {
        if (this.gridRef.el) {
            this.gridRef.el.scrollTop = 0;
        }
    }

    get hours() {
        const [start, end] = this.state.data.hours;
        const list = [];
        for (let h = start; h < end; h++) {
            list.push({ hour: h, label: `${String(h).padStart(2, "0")}:00`, isBreak: this.isBreak(h) });
        }
        return list;
    }

    isBreak(hour) {
        const [bStart, bEnd] = this.state.data.break;
        return hour >= bStart && hour < bEnd;
    }

    get gridHeight() {
        const [start, end] = this.state.data.hours;
        return (end - start) * HOUR_PX;
    }

    get breakStyle() {
        const [start] = this.state.data.hours;
        const [bStart, bEnd] = this.state.data.break;
        return `top:${(bStart - start) * HOUR_PX}px;height:${(bEnd - bStart) * HOUR_PX}px;`;
    }

    get days() {
        const today = this.state.now.toISODate();
        const days = [];
        for (let i = 0; i < WORK_DAYS; i++) {
            const day = this.state.weekStart.plus({ days: i });
            days.push({
                index: i,
                date: day,
                iso: day.toISODate(),
                name: day.setLocale("fr").toFormat("cccc"),
                label: day.setLocale("fr").toFormat("d LLL"),
                isToday: day.toISODate() === today,
                isPast: day.toISODate() < today,
            });
        }
        return days;
    }

    get weekLabel() {
        const start = this.state.weekStart.setLocale("fr");
        const end = this.weekEnd.minus({ days: 1 }).setLocale("fr");
        if (start.month === end.month) {
            return `${start.toFormat("d")} – ${end.toFormat("d LLLL yyyy")}`;
        }
        return `${start.toFormat("d LLL")} – ${end.toFormat("d LLL yyyy")}`;
    }

    get isCurrentWeek() {
        return this.state.weekStart.hasSame(DateTime.local(), "week");
    }

    visitsForDay(day) {
        const [hStart, hEnd] = this.state.data.hours;
        const items = [];
        for (const visit of this.state.data.visits) {
            if (!visit.start) {
                continue;
            }
            const start = deserializeDateTime(visit.start);
            if (start.toISODate() !== day.iso) {
                continue;
            }
            const end = visit.end ? deserializeDateTime(visit.end) : start.plus({ hours: visit.duration });
            const startMin = start.hour * 60 + start.minute;
            const endMin = Math.max(startMin + 10, end.hour * 60 + end.minute);
            items.push({ visit, start, end, startMin, endMin });
        }
        return layoutDay(items).map((item) => {
            const top = Math.max(0, ((item.startMin - hStart * 60) / 60) * HOUR_PX);
            const bottom = Math.min(this.gridHeight, ((item.endMin - hStart * 60) / 60) * HOUR_PX);
            const width = 100 / item.lanes;
            return {
                ...item,
                style:
                    `top:${top}px;height:${Math.max(22, bottom - top - 2)}px;` +
                    `left:calc(${item.lane * width}% + 2px);width:calc(${width}% - 4px);` +
                    `--mt-type:${TYPE_COLORS[item.visit.type] || "#64748b"};` +
                    `--mt-doctor:${this.doctorColorMap[item.visit.doctor_id] || "#94a3b8"};`,
                timeLabel: `${item.start.toFormat("HH:mm")} – ${item.end.toFormat("HH:mm")}`,
                compact: bottom - top < 44,
                outOfRange: item.startMin < hStart * 60 || item.startMin >= hEnd * 60,
            };
        });
    }

    get nowLineStyle() {
        const [hStart, hEnd] = this.state.data.hours;
        const minutes = this.state.now.hour * 60 + this.state.now.minute;
        if (minutes < hStart * 60 || minutes > hEnd * 60) {
            return null;
        }
        return `top:${((minutes - hStart * 60) / 60) * HOUR_PX}px;`;
    }

    get weekCount() {
        return this.state.data.visits.filter((v) => v.state !== "absent").length;
    }

    get backlog() {
        const query = this.state.search.trim().toLowerCase();
        const items = this.state.data.to_plan;
        if (!query) {
            return items;
        }
        return items.filter((v) =>
            [v.worker, v.employer, v.name, v.job].some((text) => (text || "").toLowerCase().includes(query))
        );
    }

    dueInfo(visit) {
        if (!visit.due_date) {
            return null;
        }
        const due = DateTime.fromISO(visit.due_date);
        const days = Math.round(due.diff(DateTime.local().startOf("day"), "days").days);
        if (days < 0) {
            return { cls: "text-bg-danger", label: `En retard de ${-days} j` };
        }
        if (days <= 30) {
            return { cls: "text-bg-warning", label: `Échéance ${due.toFormat("dd/MM")}` };
        }
        return { cls: "text-bg-light", label: `Échéance ${due.toFormat("dd/MM")}` };
    }

    doctorInitials(name) {
        return (name || "?")
            .replace(/^Dr\.?\s+/i, "")
            .split(/\s+/)
            .slice(0, 2)
            .map((part) => part[0])
            .join("")
            .toUpperCase();
    }

    doctorColor(doctorId) {
        return this.doctorColorMap[doctorId] || "#94a3b8";
    }

    // ------------------------------------------------------------------
    // Navigation et filtres
    // ------------------------------------------------------------------
    async shiftWeek(delta) {
        this.state.weekStart = this.state.weekStart.plus({ weeks: delta });
        await this.load();
    }

    async goToday() {
        this.state.weekStart = DateTime.local().startOf("week");
        await this.load();
    }

    async onDoctorChange(ev) {
        this.state.doctorId = parseInt(ev.target.value) || 0;
        await this.load();
    }

    async onCenterChange(ev) {
        this.state.centerId = parseInt(ev.target.value) || 0;
        await this.load();
    }

    onSearch(ev) {
        this.state.search = ev.target.value;
    }

    async generateDue() {
        const result = await this.orm.call("mt.visit", "planning_generate_due", []);
        this.notification.add(result.message, { type: result.count ? "success" : "info" });
        await this.load();
    }

    // ------------------------------------------------------------------
    // Glisser-déposer
    // ------------------------------------------------------------------
    onDragStart(ev, visit) {
        this.dragged = visit;
        ev.dataTransfer.effectAllowed = "move";
        ev.dataTransfer.setData("text/plain", String(visit.id));
        ev.currentTarget.classList.add("mt-dragging");
    }

    onDragEnd(ev) {
        ev.currentTarget.classList.remove("mt-dragging");
        this.dragged = null;
        this.state.preview = null;
        this.state.dropDay = null;
    }

    computeSlot(ev, day) {
        const [hStart, hEnd] = this.state.data.hours;
        const rect = ev.currentTarget.getBoundingClientRect();
        const y = Math.max(0, ev.clientY - rect.top);
        const durationMin = Math.round(((this.dragged && this.dragged.duration) || 0.5) * 60);
        let minutes = hStart * 60 + (y / HOUR_PX) * 60;
        minutes = Math.round(minutes / SNAP_MINUTES) * SNAP_MINUTES;
        minutes = Math.min(Math.max(minutes, hStart * 60), hEnd * 60 - durationMin);
        const start = day.date.set({ hour: Math.floor(minutes / 60), minute: minutes % 60, second: 0, millisecond: 0 });
        return { start, minutes, durationMin };
    }

    onDragOver(ev, day) {
        if (!this.dragged) {
            return;
        }
        ev.preventDefault();
        ev.dataTransfer.dropEffect = "move";
        const [hStart] = this.state.data.hours;
        const { start, minutes, durationMin } = this.computeSlot(ev, day);
        this.state.dropDay = day.index;
        this.state.preview = {
            dayIndex: day.index,
            style: `top:${((minutes - hStart * 60) / 60) * HOUR_PX}px;height:${(durationMin / 60) * HOUR_PX - 2}px;`,
            label: start.toFormat("HH:mm"),
        };
    }

    onDragLeave(ev, day) {
        if (!ev.currentTarget.contains(ev.relatedTarget) && this.state.dropDay === day.index) {
            this.state.preview = null;
            this.state.dropDay = null;
        }
    }

    async onDrop(ev, day) {
        ev.preventDefault();
        const visit = this.dragged;
        if (!visit) {
            return;
        }
        const { start } = this.computeSlot(ev, day);
        this.dragged = null;
        this.state.preview = null;
        this.state.dropDay = null;
        await this.schedule(visit, start);
    }

    async schedule(visit, start) {
        const result = await this.orm.call("mt.visit", "planning_schedule", [
            visit.id,
            serializeDateTime(start),
            this.state.doctorId || false,
        ]);
        if (result.ok) {
            const when = start.setLocale("fr").toFormat("cccc d LLLL 'à' HH:mm");
            this.notification.add(`${visit.worker} : visite planifiée ${when}.`, { type: "success" });
        } else {
            this.notification.add(result.message, { title: "Planification impossible", type: "warning" });
        }
        await this.load();
    }

    // ------------------------------------------------------------------
    // Ouverture des fiches
    // ------------------------------------------------------------------
    openVisit(visit) {
        this.action.doAction(
            {
                type: "ir.actions.act_window",
                res_model: "mt.visit",
                res_id: visit.id,
                views: [[false, "form"]],
                target: "new",
            },
            { onClose: () => this.load() }
        );
    }

    newVisit() {
        this.action.doAction(
            {
                type: "ir.actions.act_window",
                name: "Nouvelle visite",
                res_model: "mt.visit",
                views: [[false, "form"]],
                target: "new",
                context: { default_doctor_id: this.state.doctorId || false },
            },
            { onClose: () => this.load() }
        );
    }

    openList() {
        this.action.doAction("medecine_travail.action_mt_visit");
    }
}

registry.category("actions").add("mt_planning_board", MtPlanningBoard);
