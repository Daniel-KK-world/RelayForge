# Verifying webhook signatures

RelayForge signs every delivery with the secret of the endpoint. Verify the signature before you trust the request.

| Header | Example |
|---|---|
| `RelayForge-Timestamp` | `1700000000` |
| `RelayForge-Signature` | `t=1700000000,v1=<hmac>` |

To verify a delivery:

1. Read `t` and `v1` from `RelayForge-Signature`.
2. Compute the HMAC-SHA256 of `<t>.<raw body>` with the endpoint secret, as lowercase hex.
3. Compare it with `v1` in constant time.
4. Reject the request if `t` is too far from the current time. The examples allow 300 seconds.

Use the **raw request body**, exactly as received. If you parse the JSON and serialize it again, the bytes can change and the signature no longer matches. Take the timestamp from the signature header, because that is the signed value.

## Python

```python
import hashlib
import hmac
import re
import time


def verify(secret: str, header: str | None, raw_body: bytes, tolerance: int = 300) -> bool:
    match = re.fullmatch(r"t=([0-9]{1,12}),v1=([0-9a-f]{64})", header or "")
    if not match:
        return False
    timestamp, received = match.groups()
    signed = timestamp.encode() + b"." + raw_body
    expected = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received):
        return False
    return abs(time.time() - int(timestamp)) <= tolerance
```

With FastAPI, the raw body is `await request.body()`.

## Node.js

```js
const crypto = require("node:crypto");

function verify(secret, header, rawBody, tolerance = 300) {
  const match = /^t=([0-9]{1,12}),v1=([0-9a-f]{64})$/.exec(header ?? "");
  if (!match) return false;
  const [, timestamp, received] = match;
  const expected = crypto
    .createHmac("sha256", secret)
    .update(`${timestamp}.`)
    .update(rawBody)
    .digest();
  if (!crypto.timingSafeEqual(expected, Buffer.from(received, "hex"))) return false;
  return Math.abs(Date.now() / 1000 - Number(timestamp)) <= tolerance;
}
```

`rawBody` is a `Buffer`. With Express, use `express.raw({ type: "application/json", limit: "1mb" })` on the webhook route:

- Register the route before any global `express.json()`. Otherwise that middleware reads the body first and `rawBody` is not a `Buffer`.
- Set `limit` to fit your largest event. The Express default is 100 KB, and larger requests are rejected before you can verify them.

## Go

```go
package webhook

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"regexp"
	"strconv"
	"time"
)

var signature = regexp.MustCompile(`^t=([0-9]{1,12}),v1=([0-9a-f]{64})$`)

func Verify(secret, header string, rawBody []byte, tolerance time.Duration) bool {
	match := signature.FindStringSubmatch(header)
	if match == nil {
		return false
	}
	received, err := hex.DecodeString(match[2])
	if err != nil {
		return false
	}
	mac := hmac.New(sha256.New, []byte(secret))
	mac.Write([]byte(match[1] + "."))
	mac.Write(rawBody)
	if !hmac.Equal(mac.Sum(nil), received) {
		return false
	}
	seconds, err := strconv.ParseInt(match[1], 10, 64)
	if err != nil {
		return false
	}
	age := time.Since(time.Unix(seconds, 0))
	return age <= tolerance && age >= -tolerance
}
```

Call it with `5*time.Minute` as the tolerance.

## Replay window

The time check limits how long a captured request can be sent again. Inside that window the same request still passes, so also store the `id` field of the verified body and ignore events you have already processed. Don't use the `RelayForge-Event-Id` header for this: headers are not signed, so an attacker can change it. RelayForge retries failed deliveries, and each attempt is signed with a new timestamp, so a retry is not rejected as old.

Two attempts can arrive at the same time, and your handler can crash halfway. Save the `id` under a unique key in the same database transaction as the change it causes. For effects outside the database, such as a payment, pass the `id` as an idempotency key.

## Test values

Use these to check your implementation. The timestamp is in the past, so skip the time check or fix the clock in the test.

| Input | Value |
|---|---|
| Secret | `whsec_example` |
| Body | `{"id": "evt_1", "type": "order.created"}` |
| Header | `t=1700000000,v1=742accd731222d75e92c50f2b4dc01a7bfabe19eb7cf17dda3e92889817c06af` |
