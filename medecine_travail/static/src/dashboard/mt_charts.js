/** @odoo-module **/
// Outils communs des graphiques du tableau de bord (Chart.js livré avec Odoo).
import { loadBundle } from "@web/core/assets";

export const PALETTE = {
    blue: "#2a78d6",
    orange: "#eb6834",
    green: "#1baf7a",
    yellow: "#eda100",
    red: "#d23f3f",
    purple: "#8f5bd6",
    teal: "#3bb3c6",
    neutral: "#9a9893",
    grid: "rgba(128, 128, 128, 0.15)",
};
export const SERIES = [PALETTE.blue, PALETTE.orange, PALETTE.green, PALETTE.yellow, PALETTE.purple, PALETTE.teal,
                       "#d6457e", "#7f8c5b"];
export const APTITUDE_COLORS = { fit: PALETTE.green, fit_reserve: PALETTE.yellow, unfit_temp: PALETTE.orange,
                                 unfit: PALETTE.red };
export const TYPE_COLORS = { embauche: "#3b82f6", periodique: "#10b981", reprise: "#f59e0b",
                             pre_reprise: "#8b5cf6", demande: "#14b8a6" };

export async function loadCharts() {
    await loadBundle("web.chartjs_lib");
}

export function fmtNumber(value, digits = 0) {
    return (value || 0).toLocaleString("fr-FR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function fmtMoney(value, currency = "") {
    return `${fmtNumber(value, 0)} ${currency}`.trim();
}

/** Évolution en % d'un volume par rapport à l'an dernier (null : pas de référence). */
export function deltaPct(current, previous) {
    if (!previous) {
        return null;
    }
    return Math.round(((current - previous) / previous) * 1000) / 10;
}

/** Tracé SVG d'une petite courbe de tendance (viewBox 100 x 28). */
export function sparkPath(values) {
    if (!values || values.length < 2 || !values.some((v) => v)) {
        return "";
    }
    const max = Math.max(...values);
    const min = Math.min(...values);
    const span = max - min || 1;
    const step = 100 / (values.length - 1);
    return values
        .map((v, i) => `${i ? "L" : "M"}${(i * step).toFixed(1)},${(26 - ((v - min) / span) * 24).toFixed(1)}`)
        .join(" ");
}

function baseOptions(type, horizontal) {
    const round = type === "doughnut" || type === "pie";
    const options = {
        responsive: true,
        maintainAspectRatio: false,
        animation: { duration: 250 },
        interaction: { mode: "index", intersect: false },
        plugins: {
            legend: { position: "bottom", labels: { boxWidth: 10, boxHeight: 10, usePointStyle: true } },
            tooltip: { padding: 10, cornerRadius: 6 },
        },
    };
    if (round) {
        options.interaction = { mode: "nearest", intersect: true };
        options.cutout = type === "doughnut" ? "62%" : 0;
    } else if (horizontal) {
        options.indexAxis = "y";
        options.interaction = { mode: "nearest", axis: "y", intersect: false };
        options.scales = {
            x: { beginAtZero: true, grid: { color: PALETTE.grid }, border: { display: false },
                 ticks: { precision: 0 } },
            y: { grid: { display: false }, ticks: { autoSkip: false } },
        };
    } else {
        options.scales = {
            x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkip: true } },
            y: { beginAtZero: true, grid: { color: PALETTE.grid }, border: { display: false },
                 ticks: { precision: 0, maxTicksLimit: 5 } },
        };
    }
    return options;
}

function merge(target, source) {
    for (const [key, value] of Object.entries(source || {})) {
        if (value && typeof value === "object" && !Array.isArray(value) && typeof value !== "function"
            && target[key] && typeof target[key] === "object") {
            merge(target[key], value);
        } else {
            target[key] = value;
        }
    }
    return target;
}

/**
 * Crée (ou remplace) un graphique sur un canvas.
 * onClick(index, datasetIndex) rend les barres / parts cliquables (curseur main au survol).
 */
export function drawChart(canvas, previous, { type, labels, datasets, options = {}, horizontal = false, onClick }) {
    if (previous) {
        previous.destroy();
    }
    if (!canvas || !window.Chart) {
        return null;
    }
    // copies simples : les données de l'écran sont réactives et Chart.js décore les tableaux reçus
    labels = [...labels];
    datasets = datasets.map((ds) => ({ ...ds, data: [...ds.data] }));
    const round = type === "doughnut" || type === "pie";
    const opts = merge(baseOptions(type, horizontal), options);
    for (const ds of datasets) {
        const dsType = ds.type || type;
        if (dsType === "bar") {
            Object.assign(ds, { borderRadius: 4, borderSkipped: "start", maxBarThickness: 28, ...ds });
        } else if (dsType === "line") {
            Object.assign(ds, { borderWidth: 2, pointRadius: 2, pointHoverRadius: 4, tension: 0.25, fill: false, ...ds });
        }
    }
    if (horizontal && canvas.parentElement && labels.length > 7) {
        canvas.parentElement.style.height = `${Math.max(190, labels.length * 26)}px`; // une ligne par nom
    }
    if (round) {
        const total = (datasets[0].data || []).reduce((a, b) => a + (b || 0), 0) || 1;
        opts.plugins.legend = {
            position: "right",
            labels: {
                boxWidth: 10, boxHeight: 10, usePointStyle: true, padding: 8,
                // chaque part est nommée avec son chiffre, pas seulement au survol
                generateLabels: (chart) => {
                    const ds = chart.data.datasets[0];
                    return chart.data.labels.map((label, i) => ({
                        text: `${label} · ${fmtNumber(ds.data[i])} (${Math.round(((ds.data[i] || 0) / total) * 100)} %)`,
                        fillStyle: Array.isArray(ds.backgroundColor) ? ds.backgroundColor[i] : ds.backgroundColor,
                        strokeStyle: "transparent", pointStyle: "circle", index: i,
                        hidden: !chart.getDataVisibility(i),
                    }));
                },
            },
        };
    } else if (datasets.length === 1) {
        opts.plugins.legend.display = false;
    }
    if (onClick) {
        opts.onClick = (_event, elements) => {
            if (elements.length) {
                onClick(elements[0].index, elements[0].datasetIndex);
            }
        };
        opts.onHover = (event, elements) => {
            const target = event.native && event.native.target;
            if (target) {
                target.style.cursor = elements.length ? "pointer" : "default";
            }
        };
    }
    // eslint-disable-next-line no-undef
    return new Chart(canvas, { type, data: { labels, datasets }, options: opts });
}
