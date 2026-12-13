# RegressAI run
Mode: deterministic | Status: completed
Target: http://127.0.0.1:8001/v2
Reference: http://127.0.0.1:8001/v1
Checks: 12 | Findings: 7

## BUG-001 — contract · /products/1
Medium | New regression
Expected: Documented response matches schema
Actual: price: schema rule type failed
Reproduced: 2/2
Evidence:
- GET http://127.0.0.1:8001/v2/products/1 (200)
```sh
curl -X GET http://127.0.0.1:8001/v2/products/1 -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-69a14adb76ed8541'
```
- GET http://127.0.0.1:8001/v1/products/1 (200)
```sh
curl -X GET http://127.0.0.1:8001/v1/products/1 -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-101078b1b8a39427'
```
- GET http://127.0.0.1:8001/v2/products/1 (200)
```sh
curl -X GET http://127.0.0.1:8001/v2/products/1 -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-a84af1867ce14575'
```
## BUG-002 — negative quantity
Medium | New regression
Expected: Negative quantity returns 400; expected 400
Actual: Negative quantity returns 201; expected 400
Reproduced: 2/2
Evidence:
- POST http://127.0.0.1:8001/v2/orders (201)
```sh
curl -X POST http://127.0.0.1:8001/v2/orders -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-406f6482337cf826' -H 'Content-Type: application/json' -d '{"product_id": 1, "quantity": -1}'
```
- POST http://127.0.0.1:8001/v1/orders (400)
```sh
curl -X POST http://127.0.0.1:8001/v1/orders -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-94df5c0b7c9b966a' -H 'Content-Type: application/json' -d '{"product_id": 1, "quantity": -1}'
```
- POST http://127.0.0.1:8001/v2/orders (201)
```sh
curl -X POST http://127.0.0.1:8001/v2/orders -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-9a98ec3de56c5a0a' -H 'Content-Type: application/json' -d '{"product_id": 1, "quantity": -1}'
```
## BUG-003 — stock limit
Medium | New regression
Expected: Quantity above stock returns 400; expected 400
Actual: Quantity above stock returns 201; expected 400
Reproduced: 2/2
Evidence:
- POST http://127.0.0.1:8001/v2/orders (201)
```sh
curl -X POST http://127.0.0.1:8001/v2/orders -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-4c93c1497427461f' -H 'Content-Type: application/json' -d '{"product_id": 1, "quantity": 21}'
```
- POST http://127.0.0.1:8001/v1/orders (400)
```sh
curl -X POST http://127.0.0.1:8001/v1/orders -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-8f4a633dbff58ace' -H 'Content-Type: application/json' -d '{"product_id": 1, "quantity": 21}'
```
- POST http://127.0.0.1:8001/v2/orders (201)
```sh
curl -X POST http://127.0.0.1:8001/v2/orders -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-e6295b093b6a902a' -H 'Content-Type: application/json' -d '{"product_id": 1, "quantity": 21}'
```
## BUG-004 — duplicate order
High | New regression
Expected: Same idempotency key returns order IDs 1 and 1; expected same ID
Actual: Same idempotency key returns order IDs 1 and 2; expected same ID
Reproduced: 2/2
Evidence:
- POST http://127.0.0.1:8001/v2/orders (201)
```sh
curl -X POST http://127.0.0.1:8001/v2/orders -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-5eb662320dfe6771' -H 'Idempotency-Key: same-order' -H 'Content-Type: application/json' -d '{"product_id": 1, "quantity": 2}'
```
- POST http://127.0.0.1:8001/v2/orders (201)
```sh
curl -X POST http://127.0.0.1:8001/v2/orders -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-5eb662320dfe6771' -H 'Idempotency-Key: same-order' -H 'Content-Type: application/json' -d '{"product_id": 1, "quantity": 2}'
```
- POST http://127.0.0.1:8001/v1/orders (201)
```sh
curl -X POST http://127.0.0.1:8001/v1/orders -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-9aeee164746ba78a' -H 'Idempotency-Key: same-order' -H 'Content-Type: application/json' -d '{"product_id": 1, "quantity": 2}'
```
- POST http://127.0.0.1:8001/v1/orders (201)
```sh
curl -X POST http://127.0.0.1:8001/v1/orders -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-9aeee164746ba78a' -H 'Idempotency-Key: same-order' -H 'Content-Type: application/json' -d '{"product_id": 1, "quantity": 2}'
```
- POST http://127.0.0.1:8001/v2/orders (201)
```sh
curl -X POST http://127.0.0.1:8001/v2/orders -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-8c749bcf259269ec' -H 'Idempotency-Key: same-order' -H 'Content-Type: application/json' -d '{"product_id": 1, "quantity": 2}'
```
- POST http://127.0.0.1:8001/v2/orders (201)
```sh
curl -X POST http://127.0.0.1:8001/v2/orders -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-8c749bcf259269ec' -H 'Idempotency-Key: same-order' -H 'Content-Type: application/json' -d '{"product_id": 1, "quantity": 2}'
```
## BUG-005 — read after write
High | New regression
Expected: GET quantity is 2; expected 2
Actual: GET quantity is 3; expected 2
Reproduced: 2/2
Evidence:
- POST http://127.0.0.1:8001/v2/orders (201)
```sh
curl -X POST http://127.0.0.1:8001/v2/orders -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-e28242d87d65b909' -H 'Content-Type: application/json' -d '{"product_id": 1, "quantity": 2}'
```
- GET http://127.0.0.1:8001/v2/orders/1 (200)
```sh
curl -X GET http://127.0.0.1:8001/v2/orders/1 -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-e28242d87d65b909'
```
- POST http://127.0.0.1:8001/v1/orders (201)
```sh
curl -X POST http://127.0.0.1:8001/v1/orders -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-838b276b785d3f5b' -H 'Content-Type: application/json' -d '{"product_id": 1, "quantity": 2}'
```
- GET http://127.0.0.1:8001/v1/orders/1 (200)
```sh
curl -X GET http://127.0.0.1:8001/v1/orders/1 -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-838b276b785d3f5b'
```
- POST http://127.0.0.1:8001/v2/orders (201)
```sh
curl -X POST http://127.0.0.1:8001/v2/orders -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-f891c394b527e3c4' -H 'Content-Type: application/json' -d '{"product_id": 1, "quantity": 2}'
```
- GET http://127.0.0.1:8001/v2/orders/1 (200)
```sh
curl -X GET http://127.0.0.1:8001/v2/orders/1 -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-f891c394b527e3c4'
```
## BUG-006 — cancelled order payment
High | New regression
Expected: Payment after cancellation returns 409; expected 409
Actual: Payment after cancellation returns 200; expected 409
Reproduced: 2/2
Evidence:
- POST http://127.0.0.1:8001/v2/orders (201)
```sh
curl -X POST http://127.0.0.1:8001/v2/orders -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-3c514bf324a7a8f9' -H 'Content-Type: application/json' -d '{"product_id": 1, "quantity": 2}'
```
- POST http://127.0.0.1:8001/v2/orders/1/cancel (200)
```sh
curl -X POST http://127.0.0.1:8001/v2/orders/1/cancel -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-3c514bf324a7a8f9'
```
- POST http://127.0.0.1:8001/v2/orders/1/pay (200)
```sh
curl -X POST http://127.0.0.1:8001/v2/orders/1/pay -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-3c514bf324a7a8f9'
```
- POST http://127.0.0.1:8001/v1/orders (201)
```sh
curl -X POST http://127.0.0.1:8001/v1/orders -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-20cd950c58901a6f' -H 'Content-Type: application/json' -d '{"product_id": 1, "quantity": 2}'
```
- POST http://127.0.0.1:8001/v1/orders/1/cancel (200)
```sh
curl -X POST http://127.0.0.1:8001/v1/orders/1/cancel -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-20cd950c58901a6f'
```
- POST http://127.0.0.1:8001/v1/orders/1/pay (409)
```sh
curl -X POST http://127.0.0.1:8001/v1/orders/1/pay -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-20cd950c58901a6f'
```
- POST http://127.0.0.1:8001/v2/orders (201)
```sh
curl -X POST http://127.0.0.1:8001/v2/orders -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-ecae89be5eebe446' -H 'Content-Type: application/json' -d '{"product_id": 1, "quantity": 2}'
```
- POST http://127.0.0.1:8001/v2/orders/1/cancel (200)
```sh
curl -X POST http://127.0.0.1:8001/v2/orders/1/cancel -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-ecae89be5eebe446'
```
- POST http://127.0.0.1:8001/v2/orders/1/pay (200)
```sh
curl -X POST http://127.0.0.1:8001/v2/orders/1/pay -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-ecae89be5eebe446'
```
## BUG-007 — unknown coupon
High | New regression
Expected: Unknown coupon returns 404; expected 404
Actual: Unknown coupon returns 200; expected 404
Reproduced: 2/2
Evidence:
- GET http://127.0.0.1:8001/v2/coupons/UNKNOWN (200)
```sh
curl -X GET http://127.0.0.1:8001/v2/coupons/UNKNOWN -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-7d5db345d9d24ab3'
```
- GET http://127.0.0.1:8001/v1/coupons/UNKNOWN (404)
```sh
curl -X GET http://127.0.0.1:8001/v1/coupons/UNKNOWN -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-537fe205646e67c7'
```
- GET http://127.0.0.1:8001/v2/coupons/UNKNOWN (200)
```sh
curl -X GET http://127.0.0.1:8001/v2/coupons/UNKNOWN -H 'X-Lab-Run: 9672c9e1606d4dfa9c4d938d2bfed7f4-038a3e8b61a8c834'
```
