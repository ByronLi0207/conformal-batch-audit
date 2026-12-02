"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const audit = require("../docs/audit.js");

// Short, hand-computable cases keep the scanning and decision logic independent
// of the generated Python tables used for the full browser comparison.
assert.deepEqual(audit.bestWindow([0, 1, 1, 1, 0], [2, 3]), {
    local_tail: "1/10", window: [2, 4, 3],
});
assert.deepEqual(audit.bestWindow([0, 0, 0, 0, 0], [3, 2]), {
    local_tail: "1", window: [1, 2, 0],
});
assert.deepEqual(audit.bestWindow([1, 1, 0, 1, 1, 0], [2]), {
    local_tail: "2/5", window: [1, 2, 2],
});
assert.deepEqual(audit.parseBits("01100", 5), [0, 1, 1, 0, 0]);
assert.deepEqual(audit.parseBits("0, 1 1\n0 0", 5), [0, 1, 1, 0, 0]);
assert.throws(() => audit.parseBits("0.1 1 0 0", 5), /binary sequence/);
assert.throws(() => audit.parseBits("0110", 5), /5 binary values/);
assert.throws(() => audit.parseBits(Array(20).fill("10").join(","), 40), /binary sequence/);
assert.throws(() => audit.parseBits("0,,1", 2), /binary sequence/);
assert.deepEqual(audit.parseBits("  0 , 1\n1  ", 3), [0, 1, 1]);
assert.deepEqual(audit.parseBits("10".repeat(20), 40), Array.from({ length: 40 }, (_, i) => 1 - i % 2));
assert(audit.atMost("1/20", "1/20"));
assert(!audit.atMost("50000000000000001/1000000000000000000", "1/20"));
assert.equal(audit.describeWindow({ window: [13, 19, 6], p_scan: "1/2" }),
    " and 6 misses across 7 positions in the strongest window (13–19).");
assert.equal(audit.describeWindow({ window: [7, 7, 1], p_scan: "1/2" }),
    " and 1 miss across 1 position in the strongest window (7–7).");
assert.equal(audit.describeWindow({ window: [1, 4, 0], p_scan: "1" }),
    " and a scan p-value of 1.");
assert.equal(audit.describeWindow({ window: [1, 4, 1], p_scan: "1" }),
    " and a scan p-value of 1.");

const oversized = 1n << 2000n;
const hexRatio = `0x${(oversized + 1n).toString(16)}/0x${(oversized * 2n).toString(16)}`;
assert.equal(audit.displayNumber(hexRatio), 0.5);
const hexKeyData = {
    plan: { batch_size: 2, windows: [1] },
    alpha: "1/2",
    count_tails: ["1", "2/3", "1/3"],
    scan_tails: [{}, { "0x1/0x2": "0x1/0x1" }, {}],
    joint_tails: { product: { "0x2/0x3": "0x1/0x3" }, min: { "0x2/0x3": "0x1/0x3" } },
    iid_tails: ["1", "3/4", "1/4"],
};
assert.equal(audit.evaluate([1, 0], hexKeyData).p_product, "0x1/0x3");
assert.equal(audit.evaluate([1, 0], hexKeyData).flag, true);

if (process.argv[2] === "--unit") {
    console.log("Browser arithmetic unit checks passed.");
} else {
    const { cases, data } = process.argv[2] === "--stdin"
        ? JSON.parse(fs.readFileSync(0, "utf8"))
        : {
            cases: JSON.parse(fs.readFileSync(path.join(__dirname, "browser_cases.json"), "utf8")),
            data: require("../docs/audit-data.js"),
        };
    assert.equal(cases.length > 0, true);
    for (const { name, bits, expected } of cases) {
        assert.deepEqual(audit.evaluate(Array.from(bits, Number), data), expected, name);
    }
    // Check the digit-string input and clicked-bit input both end up on the
    // same mathematical path even in the presence of commas and newlines.
    const formatted = cases.map(({ bits, expected }) => ({
        parsed: audit.parseBits(Array.from(bits).join(",\n"), data.plan.batch_size), expected,
    }));
    for (const { parsed, expected } of formatted) {
        assert.deepEqual(audit.evaluate(parsed, data), expected);
    }
    const evidence = {
        cases: cases.length,
        exact_p_values_compared: cases.length * 5,
        exact_decisions_compared: cases.length,
        selected_windows_compared: cases.length,
        local_analytical_checks: 3,
        formatted_inputs_compared: formatted.length,
        passed: true,
    };
    process.stdout.write(JSON.stringify(evidence) + "\n");
}
