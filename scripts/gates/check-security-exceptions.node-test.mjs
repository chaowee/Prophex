import assert from "node:assert/strict";
import test from "node:test";

import { validateSecurityPolicy } from "./check-security-exceptions.mjs";

const base = { schemaVersion: 1, exceptions: [] };

test("an empty exception ledger is valid", () => {
  assert.equal(validateSecurityPolicy(base, "2026-10-18"), 0);
});

test("an exception must carry owner, reason, and an ISO expiry", () => {
  for (const missing of ["owner", "reason", "expiresOn"]) {
    const exception = {
      id: "CVE-2099-1",
      owner: "ops",
      reason: "upstream has no fixed release",
      expiresOn: "2099-01-01",
    };
    delete exception[missing];
    assert.throws(
      () => validateSecurityPolicy({ schemaVersion: 1, exceptions: [exception] }, "2026-10-18"),
      new RegExp(missing),
      `missing ${missing} should fail`,
    );
  }
});

test("an expired exception fails the ledger", () => {
  assert.throws(
    () =>
      validateSecurityPolicy(
        {
          schemaVersion: 1,
          exceptions: [
            {
              id: "CVE-2020-1",
              owner: "ops",
              reason: "upstream has no fixed release",
              expiresOn: "2026-01-01",
            },
          ],
        },
        "2026-10-18",
      ),
    /expired/,
  );
});

test("an unknown policy schema is rejected instead of silently accepted", () => {
  assert.throws(() => validateSecurityPolicy({ schemaVersion: 2, exceptions: [] }), /schemaVersion/);
});
