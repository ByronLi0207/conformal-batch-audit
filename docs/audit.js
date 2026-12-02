/* Finite-sample lookup for the fixed page design. */
(function expose(root) {
    "use strict";

    function unpack(value) {
        const [numerator, denominator = "1"] = value.split("/");
        return [BigInt(numerator), BigInt(denominator)];
    }

    function simplify(numerator, denominator) {
        let a = numerator;
        let b = denominator;
        while (b !== 0n) {
            [a, b] = [b, a % b];
        }
        const n = numerator / a;
        const d = denominator / a;
        return d === 1n ? String(n) : `${n}/${d}`;
    }

    function atMost(left, right) {
        const [a, b] = unpack(left);
        const [c, d] = unpack(right);
        return a * d <= c * b;
    }

    function multiply(left, right) {
        const [a, b] = unpack(left);
        const [c, d] = unpack(right);
        return simplify(a * c, b * d);
    }

    function choose(n, k) {
        if (k < 0 || k > n) return 0n;
        let coefficient = 1n;
        for (let i = 1; i <= Math.min(k, n - k); i += 1) {
            coefficient = coefficient * BigInt(n - i + 1) / BigInt(i);
        }
        return coefficient;
    }

    function upperNumerators(batchSize, missCount, width) {
        const tails = new Array(width + 1);
        let numerator = 0n;
        for (let j = width; j >= 0; j -= 1) {
            numerator += choose(missCount, j) * choose(batchSize - missCount, width - j);
            tails[j] = numerator;
        }
        return tails;
    }

    function bestWindow(bits, windows) {
        const prefix = [0];
        for (const bit of bits) prefix.push(prefix[prefix.length - 1] + bit);
        const batchSize = bits.length;
        const missCount = prefix[batchSize];
        let best = null;
        for (const width of [...windows].sort((a, b) => a - b)) {
            const denominator = choose(batchSize, width);
            const numerators = upperNumerators(batchSize, missCount, width);
            for (let i = 0; i + width <= batchSize; i += 1) {
                const misses = prefix[i + width] - prefix[i];
                const numerator = numerators[misses];
                if (best === null || numerator * best.denominator < best.numerator * denominator) {
                    best = { numerator, denominator, window: [i + 1, i + width, misses] };
                }
            }
        }
        return { local_tail: simplify(best.numerator, best.denominator), window: best.window };
    }

    function parseBits(text, size) {
        const input = text.trim();
        const tokens = /^[01]*$/u.test(input) ? Array.from(input) : input.split(/\s*,\s*|\s+/u);
        if (tokens.some(bit => bit !== "0" && bit !== "1")) {
            throw new RangeError("Use a binary sequence or separate individual 0 and 1 values with commas or spaces.");
        }
        if (tokens.length !== size) throw new RangeError(`Enter exactly ${size} binary values.`);
        return tokens.map(Number);
    }

    function lookup(table, key) {
        if (Object.prototype.hasOwnProperty.call(table, key)) return table[key];
        const [n, d] = unpack(key);
        const hexKey = `0x${n.toString(16)}/0x${d.toString(16)}`;
        if (Object.prototype.hasOwnProperty.call(table, hexKey)) return table[hexKey];
        throw new Error("The exact probability tables do not cover this state.");
    }

    function evaluate(bits, data) {
        if (!Array.isArray(bits) || bits.length !== data.plan.batch_size ||
                bits.some(bit => bit !== 0 && bit !== 1)) {
            throw new RangeError(`Enter exactly ${data.plan.batch_size} binary values.`);
        }
        const miss_count = bits.reduce((sum, bit) => sum + bit, 0);
        const { local_tail, window } = bestWindow(bits, data.plan.windows);
        const p_count = data.count_tails[miss_count];
        const p_scan = lookup(data.scan_tails[miss_count], local_tail);
        const p_product = lookup(data.joint_tails.product, multiply(p_count, p_scan));
        const p_min = lookup(data.joint_tails.min, atMost(p_count, p_scan) ? p_count : p_scan);
        const p_iid = data.iid_tails[miss_count];
        return {
            miss_count, window, local_tail, p_count, p_scan, p_product, p_min, p_iid,
            flag: atMost(p_product, data.alpha),
        };
    }

    function displayNumber(value) {
        const [n, d] = unpack(value);
        const numerator = Number(n);
        const denominator = Number(d);
        if (n === 0n || (Number.isFinite(numerator) && Number.isFinite(denominator))) {
            return numerator / denominator;
        }
        // Scale the leading bits separately so a finite ratio survives even
        // when the two terms individually exceed the floating-point range.
        const nShift = Math.max(0, n.toString(2).length - 53);
        const dShift = Math.max(0, d.toString(2).length - 53);
        const leadingRatio = Number(n >> BigInt(nShift)) / Number(d >> BigInt(dShift));
        const exponent = nShift - dShift;
        return exponent >= -1022
            ? leadingRatio * 2 ** exponent
            : leadingRatio * 2 ** (exponent + 1022) * 2 ** -1022;
    }

    function describeWindow(evaluation, batchSize) {
        const [start, end, misses] = evaluation.window;
        const interval = `${start}–${end}`;
        if (evaluation.miss_count === 0 || evaluation.miss_count === batchSize) {
            return `, with all windows tied (showing ${interval}).`;
        }
        const unit = misses === 1 ? "miss" : "misses";
        const width = end - start + 1;
        const positions = width === 1 ? "position" : "positions";
        return ` and ${misses} ${unit} across ${width} ${positions} in the strongest window (${interval}).`;
    }

    const api = { atMost, bestWindow, parseBits, evaluate, displayNumber, describeWindow };
    if (typeof module === "object" && module.exports) module.exports = api;
    else root.conformalAudit = api;
}(globalThis));
