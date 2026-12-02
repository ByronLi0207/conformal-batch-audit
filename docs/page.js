(function setup() {
    "use strict";

    const audit = globalThis.conformalAudit;
    const data = globalThis.conformalAuditData;
    const byId = id => document.getElementById(id);
    const newElement = (tag, className, text) => {
        const element = document.createElement(tag);
        if (className) element.className = className;
        if (text !== undefined) element.textContent = text;
        return element;
    };
    const resultPanel = byId("result");
    if (!audit || !data) {
        resultPanel.textContent = "Audit data could not load. Keep all files in this directory together.";
        return;
    }

    const { n_calibration, rank, batch_size, windows } = data.plan;
    const alpha = audit.displayNumber(data.alpha);
    const percent = (value, digits = 0) => `${(100 * value).toFixed(digits)}%`;
    const probability = value => {
        const approximate = audit.displayNumber(value);
        return approximate < 0.001
            ? approximate.toExponential(2).replace("e-", "e−")
            : approximate.toFixed(3);
    };

    const fixtureNames = { dispersed: "Dispersed misses", clustered: "Clustered misses" };
    const methods = [
        ["product", "Exact product"], ["min", "Exact minimum"], ["count", "Count only"],
        ["scan", "Scan only"], ["iid", "Naive binomial"],
    ];
    const fixtureButtons = new Map();
    const cells = [];
    const pasteDetails = byId("sequence-input");
    const sequence = byId("sequence");
    const pasteError = byId("paste-error");
    let bits = Array(batch_size).fill(0);

    document.documentElement.style.setProperty("--batch-size", batch_size);
    byId("plan").replaceChildren(
        newElement("span", "", `${n_calibration} calibration scores · rank ${rank} · ${batch_size} predictions`),
        newElement("span", "", `${percent(rank / (n_calibration + 1), 1)} marginal coverage · windows ${windows.join(" and ")}`),
    );

    function render() {
        const row = audit.evaluate(bits, data);
        const [start, end, misses] = row.window;
        for (const [i, cell] of cells.entries()) {
            cell.setAttribute("aria-pressed", String(Boolean(bits[i])));
            cell.classList.toggle("in-window", i + 1 >= start && i + 1 <= end);
        }
        for (const [label, button] of fixtureButtons) {
            const sameBits = bits.every((bit, index) => bit === data.fixtures[label][index]);
            button.setAttribute("aria-pressed", String(sameBits));
        }
        for (const [method] of methods) {
            const p = row[`p_${method}`];
            const output = byId(`p-${method}`);
            output.textContent = probability(p);
            output.title = `Exact fraction ${p}`;
        }
        byId("p-product").classList.toggle("flag", row.flag);
        const coverage = percent(1 - row.miss_count / batch_size, 1);
        const outcome = newElement("strong", row.flag ? "flag" : "", row.flag
            ? `Product flags at ${percent(alpha)}.`
            : `Product does not flag at ${percent(alpha)}.`);
        const hasLocationInformation = row.miss_count > 0 && row.miss_count < batch_size;
        const windowText = hasLocationInformation
            ? `strongest window ${start}–${end} · ${misses} of ${end - start + 1} missed.`
            : `all windows tie given this miss total · showing ${start}–${end}.`;
        const selected = newElement("span", "", `${coverage} covered · ${windowText}`);
        resultPanel.replaceChildren(outcome, selected);
    }

    function setBatch(next) {
        bits = next.slice();
        render();
    }

    for (const [label, fixture] of Object.entries(data.fixtures)) {
        const example = audit.evaluate(fixture, data);
        const button = newElement("button", "example");
        button.type = "button";
        button.dataset.batch = label;
        const summary = newElement("span");
        const coverage = `${percent(1 - example.miss_count / batch_size)} covered · ${example.miss_count} misses`;
        summary.append(
            newElement("span", "example-name", fixtureNames[label]),
            newElement("span", "example-coverage", coverage),
        );
        const strip = newElement("span", "strip");
        strip.setAttribute("aria-hidden", "true");
        for (const bit of fixture) strip.append(newElement("i", bit ? "miss" : ""));
        if (example.flag) {
            const [start, end] = example.window;
            const outline = newElement("span");
            outline.style.setProperty("--from", percent((start - 1) / batch_size, 3));
            outline.style.setProperty("--width", percent((end - start + 1) / batch_size, 3));
            strip.append(outline);
        }
        const value = newElement("span", `example-value${example.flag ? " flag" : ""}`, probability(example.p_product));
        button.setAttribute("aria-label", `${fixtureNames[label]}, ${coverage}, product p-value ${probability(example.p_product)}`);
        value.append(newElement("small", "", "Product p-value"));
        button.append(summary, strip, value);
        button.addEventListener("click", () => setBatch(fixture));
        byId("examples").append(button);
        fixtureButtons.set(label, button);
    }

    let activeCell = 0;
    function makeCurrent(index) {
        cells[activeCell].tabIndex = -1;
        cells[index].tabIndex = 0;
        activeCell = index;
    }
    for (let i = 0; i < batch_size; i += 1) {
        const button = newElement("button", "cell", i + 1);
        button.type = "button";
        button.tabIndex = i === activeCell ? 0 : -1;
        button.setAttribute("aria-label", `Miss at prediction ${i + 1}`);
        button.addEventListener("focus", () => makeCurrent(i));
        button.addEventListener("click", () => {
            bits[i] = 1 - bits[i];
            render();
        });
        cells.push(button);
        byId("cells").append(button);
    }
    byId("cells").addEventListener("keydown", event => {
        const next = {
            ArrowLeft: Math.max(0, activeCell - 1),
            ArrowRight: Math.min(batch_size - 1, activeCell + 1),
            Home: 0,
            End: batch_size - 1,
        }[event.key];
        if (next === undefined) return;
        event.preventDefault();
        cells[next].focus();
    });
    byId("reset").addEventListener("click", () => setBatch(Array(batch_size).fill(0)));
    pasteDetails.addEventListener("toggle", () => {
        if (!pasteDetails.open) return;
        sequence.value = bits.join("");
        sequence.removeAttribute("aria-invalid");
        pasteError.hidden = true;
    });
    byId("paste-form").addEventListener("submit", event => {
        event.preventDefault();
        try {
            setBatch(audit.parseBits(sequence.value, batch_size));
            pasteDetails.open = false;
            pasteDetails.querySelector("summary").focus();
        } catch (error) {
            pasteError.textContent = error.message;
            pasteError.hidden = false;
            sequence.setAttribute("aria-invalid", "true");
            sequence.focus();
        }
    });

    const chart = byId("bench-chart");
    const sizes = Object.fromEntries(Object.entries(data.null_sizes).map(([method, p]) => [method, audit.displayNumber(p)]));
    const axisLimit = Math.max(alpha, ...Object.values(sizes)) * 1.12;
    chart.style.setProperty("--target", percent(alpha / axisLimit, 4));
    for (const [method, name] of methods) {
        const bar = newElement("div", "bar-row");
        const track = newElement("div", "bar-track");
        track.setAttribute("aria-hidden", "true");
        const fill = newElement("div", `bar-fill ${method}`);
        track.append(fill);
        bar.style.setProperty("--observed", percent(sizes[method] / axisLimit, 4));
        bar.append(newElement("span", "", name), track, newElement("strong", "bar-number", percent(sizes[method], 2)));
        chart.append(bar);
    }
    const scale = newElement("div", "bench-scale");
    scale.append(newElement("span", "", `${percent(alpha)} nominal cutoff`));
    chart.append(scale);
    byId("method-link").addEventListener("click", () => { byId("method").open = true; });

    setBatch(data.fixtures.clustered);
}());
