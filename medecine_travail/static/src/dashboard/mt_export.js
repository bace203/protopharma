/** @odoo-module **/
// Outils d'un bloc du tableau de bord : « Agrandir » (plein écran) et export Excel (affiché ou détaillé).
import { Component, onWillUnmount, useRef, useState } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";

export function downloadXlsx(result) {
    const bytes = Uint8Array.from(atob(result.data), (c) => c.charCodeAt(0));
    const blob = new Blob([bytes], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = result.filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export class MtCardTools extends Component {
    static template = "medecine_travail.CardTools";
    static props = {
        title: String,
        display: { type: Function, optional: true }, // () => [{name, columns, rows}] : les chiffres affichés
        detail: { type: Function, optional: true }, // () => {kind, extra} : les fiches derrière le bloc
        filters: { type: Function, optional: true }, // () => {center_id, doctor_id, date_from, date_to}
        expand: { type: Boolean, optional: true },
    };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.root = useRef("root");
        this.state = useState({ open: false, busy: false, max: false });
        this.onKey = (ev) => {
            if (ev.key === "Escape" && this.state.max) {
                this.toggleMax();
            }
        };
        this.onOutside = (ev) => {
            if (this.state.open && this.root.el && !this.root.el.contains(ev.target)) {
                this.state.open = false;
            }
        };
        document.addEventListener("click", this.onOutside, true);
        onWillUnmount(() => {
            document.removeEventListener("click", this.onOutside, true);
            document.removeEventListener("keydown", this.onKey);
            if (this.state.max) {
                document.body.classList.remove("mt-has-max");
            }
        });
    }

    toggleMax() {
        const card = this.root.el && this.root.el.closest(".mt-card");
        if (!card) {
            return;
        }
        this.state.max = !this.state.max;
        card.classList.toggle("mt-card-max", this.state.max);
        document.body.classList.toggle("mt-has-max", this.state.max);
        document[this.state.max ? "addEventListener" : "removeEventListener"]("keydown", this.onKey);
        // les graphiques suivent la nouvelle taille
        setTimeout(() => window.dispatchEvent(new Event("resize")), 60);
    }

    async run(call) {
        this.state.open = false;
        this.state.busy = true;
        try {
            downloadXlsx(await call());
        } catch (error) {
            this.notification.add(error?.data?.message || error.message || "Export impossible.", { type: "danger" });
        } finally {
            this.state.busy = false;
        }
    }

    exportDisplay() {
        return this.run(() =>
            this.orm.call("mt.dashboard", "export_xlsx", [this.props.display()], { filename: this.props.title })
        );
    }

    exportDetail() {
        const { kind, extra } = this.props.detail();
        return this.run(() =>
            this.orm.call("mt.dashboard", "export_detail", [kind], {
                ...(this.props.filters ? this.props.filters() : {}),
                extra,
                title: this.props.title,
            })
        );
    }
}
