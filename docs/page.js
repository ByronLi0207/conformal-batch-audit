(function setup() {
    "use strict";

    const audit = globalThis.conformalAudit;
    const data = globalThis.conformalAuditData;
    const byId = id => document.getElementById(id);
    const result = byId("result");
    if (!audit || !data) {
        result.textContent = "Audit data could not load. Keep the files in this directory together.";
        return;
    }

    const { batch_size } = data.plan;
    const alpha = audit.displayNumber(data.alpha);
    const methods = [
        ["product", "Exact product"], ["min", "Exact minimum"], ["count", "Count only"],
        ["scan", "Scan only"], ["iid", "Naive binomial"],
    ];
    const presets = { ...data.fixtures, covered: Array(batch_size).fill(0) };
    const referenceRows = ["dispersed", "clustered"].map(key => ({
        key,
        label: key === "dispersed" ? "Dispersed misses" : "Clustered misses",
        bits: data.fixtures[key],
        p: audit.evaluate(data.fixtures[key], data).p_product,
    }));
    const percent = (value, digits = 0) => (100 * value).toFixed(digits) + "%";
    const probability = value => {
        const approximate = audit.displayNumber(value);
        return approximate < 0.001
            ? approximate.toExponential(2).replace("e-", "e−")
            : approximate.toFixed(3);
    };
    const preset = byId("batch-preset");
    const position = byId("position");
    const miss = byId("miss");
    const pasteDetails = byId("sequence-input");
    const pasteSummary = pasteDetails.querySelector("summary");
    const sequence = byId("sequence");
    const pasteError = byId("paste-error");
    const pasteConflict = byId("paste-conflict");
    const pasteSubmit = byId("paste-submit");
    const chart = byId("audit-chart");
    const plot = byId("chart-plot");
    position.max = batch_size;

    let bits = data.fixtures.clustered.slice();
    let evaluation = audit.evaluate(bits, data);
    let chartWidth = 0;
    let draftPending = false;
    let draftBase = "";

    function svgElement(parent, tag, attributes, label) {
        const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
        for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
        if (label !== undefined) element.textContent = label;
        parent.append(element);
        return element;
    }

    function drawChart() {
        const width = Math.round(chart.getBoundingClientRect().width);
        if (!width) return;
        chartWidth = width;
        const narrow = width < 620;
        const left = narrow ? 12 : 132;
        const right = width - (narrow ? 12 : 123);
        const selected = preset.value;
        const chartRows = referenceRows.some(row => row.key === selected) ? referenceRows
            : [...referenceRows, {
                key: selected, label: selected === "covered" ? "All covered" : "Edited batch",
                bits, p: evaluation.p_product,
            }];
        const rows = chartRows.map((_, i) => (narrow ? 46 : 43) + i * (narrow ? 58 : 53));
        const axis = rows[rows.length - 1] + (narrow ? 35 : 34);
        const height = axis + 42;
        const currentY = rows[chartRows.findIndex(row => row.key === selected)];
        const x = index => left + (index - 1) / (batch_size - 1) * (right - left);
        const [start, end] = evaluation.window;
        const active = Number(position.value);
        const next = document.createDocumentFragment();
        chart.setAttribute("viewBox", "0 0 " + width + " " + height);
        chart.setAttribute("height", height);

        if (!narrow) {
            svgElement(next, "text", {
                x: width - 1, y: 15, class: "axis-label", "text-anchor": "end",
            }, "Product p-value");
        }
        for (const [i, row] of chartRows.entries()) {
            const isCurrent = row.key === selected;
            const y = rows[i];
            const textY = narrow ? y - 20 : y + 5;
            svgElement(next, "text", {
                x: 0, y: textY, class: "row-label" + (isCurrent ? " current-label" : ""),
            }, row.label);
            const valueAttributes = {
                x: width - 1, y: textY, class: "chart-value", "text-anchor": "end",
            };
            if (isCurrent) {
                valueAttributes.id = "p-product";
                valueAttributes.title = "Exact fraction " + row.p;
                if (evaluation.flag) valueAttributes.class += " flagged-value";
            }
            svgElement(next, "text", valueAttributes, (narrow ? "Product p = " : "") + probability(row.p));
            svgElement(next, "line", {
                x1: left, x2: right, y1: y, y2: y,
                class: isCurrent ? "chart-rule selected-rule" : "chart-rule",
            });
            row.bits.forEach((value, j) => {
                const point = x(j + 1);
                if (value) {
                    svgElement(next, "line", {
                        x1: point, x2: point, y1: y - 10, y2: y + 10, class: "miss-mark",
                    });
                } else {
                    svgElement(next, "circle", { cx: point, cy: y, r: 2.25, class: "covered-mark" });
                }
            });
        }

        if (evaluation.p_scan !== "1") {
            const bracketY = currentY + 14;
            const path = "M " + x(start) + " " + (bracketY - 4) + " v 4 H " + x(end) + " v -4";
            svgElement(next, "path", { d: path, class: "window-mark" });
        }
        svgElement(next, "line", {
            x1: x(active), x2: x(active), y1: currentY - 14, y2: currentY + 12, class: "position-mark",
        });

        svgElement(next, "line", { x1: left, x2: right, y1: axis, y2: axis, class: "chart-axis" });
        const stops = [...new Set([1, ...[10, 20, 30].filter(j => j < batch_size), batch_size])];
        for (const stop of stops) {
            const point = x(stop);
            svgElement(next, "line", { x1: point, x2: point, y1: axis, y2: axis + 4, class: "chart-axis" });
            svgElement(next, "text", {
                x: point, y: axis + 18, "text-anchor": "middle", class: "axis-label",
            }, stop);
        }
        svgElement(next, "text", {
            x: (left + right) / 2, y: height - 5, class: "axis-label", "text-anchor": "middle",
        }, "Position in the audit batch");

        const target = svgElement(next, "rect", {
            x: left - 5, y: currentY - 12, width: right - left + 10, height: 24,
            fill: "transparent", class: "position-target",
        });
        target.addEventListener("click", event => {
            const bounds = chart.getBoundingClientRect();
            const point = (event.clientX - bounds.left) / bounds.width * width;
            const nearest = Math.round((point - left) / (right - left) * (batch_size - 1)) + 1;
            position.value = Math.min(batch_size, Math.max(1, nearest));
            toggleMiss();
        });

        plot.replaceChildren(next);
    }

    function updatePosition() {
        byId("position-value").textContent = position.value;
        miss.checked = Boolean(bits[Number(position.value) - 1]);
        drawChart();
    }

    function syncPastePanel() {
        const current = bits.join("");
        if (!draftPending) {
            draftBase = current;
            sequence.value = current;
        }
        const stale = draftPending && draftBase !== current;
        pasteConflict.hidden = !stale;
        pasteSubmit.textContent = stale ? "Replace chart with draft" : "Apply sequence";
    }

    function render() {
        evaluation = audit.evaluate(bits, data);
        preset.value = Object.keys(presets).find(key => bits.every((bit, i) => bit === presets[key][i])) || "custom";
        for (const [method] of methods) {
            if (method === "product") continue;
            const p = evaluation["p_" + method];
            const value = byId("p-" + method);
            value.textContent = probability(p);
            value.title = "Exact fraction " + p;
        }
        const coverage = percent(1 - evaluation.miss_count / batch_size, 1);
        const decision = evaluation.flag ? "flags" : "does not flag";
        result.textContent = "The product test " + decision + " at " + percent(alpha) + " with " + coverage +
            " coverage" + audit.describeWindow(evaluation);
        syncPastePanel();
        updatePosition();
    }

    function toggleMiss() {
        const i = Number(position.value) - 1;
        bits[i] = 1 - bits[i];
        render();
    }

    preset.addEventListener("change", () => {
        bits = presets[preset.value].slice();
        render();
    });
    position.addEventListener("input", updatePosition);
    position.addEventListener("keydown", event => {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        toggleMiss();
    });
    miss.addEventListener("change", toggleMiss);
    function clearPasteError() {
        sequence.removeAttribute("aria-invalid");
        pasteError.hidden = true;
    }
    sequence.addEventListener("input", () => {
        draftPending = true;
        clearPasteError();
        syncPastePanel();
    });
    byId("paste-form").addEventListener("submit", event => {
        event.preventDefault();
        try {
            bits = audit.parseBits(sequence.value, batch_size);
            draftPending = false;
            clearPasteError();
            render();
            pasteDetails.open = false;
            pasteSummary.focus();
        } catch (error) {
            pasteError.textContent = error.message;
            pasteError.hidden = false;
            sequence.setAttribute("aria-invalid", "true");
            sequence.focus();
        }
    });

    for (const [key, label] of methods) {
        const row = byId("null-rates").insertRow();
        const header = document.createElement("th");
        header.scope = "row";
        header.textContent = label;
        row.append(header);
        const value = row.insertCell();
        value.textContent = percent(audit.displayNumber(data.null_sizes[key]), 2);
        value.title = "Exact fraction " + data.null_sizes[key];
    }

    new ResizeObserver(() => {
        if (Math.round(chart.getBoundingClientRect().width) !== chartWidth) drawChart();
    }).observe(chart);
    render();
}());
