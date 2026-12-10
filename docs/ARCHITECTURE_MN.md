# MT5 судалгаанаас ажиллагааны систем хүртэл

## Зорилго ба өнөөгийн зааг

Зардал, гүйцэтгэл, тасалдал, өгөгдлийн чанарыг хамруулан шалгаж болох forex
систем хөгжүүлнэ. Ашигтай эсэхийг өгөгдөл, туршилт шийднэ. Одоогийн repository
нь source-level reference policy болон тусдаа closed-bar strategy hypothesis.
Broker adapter, durable state, order executor, operational paper trader байхгүй.

## Зорилтот бүтэц

```mermaid
flowchart TD
    D["Broker data"] --> N["UTC normalization"]
    N --> H["Closed-bar hypothesis"]
    N --> R["Offline research"]
    R -. "батлагдсан хувилбар" .-> F["Optional statistical filter"]
    H --> F
    F --> G["Deterministic risk gate"]
    B["Broker truth and news"] --> G
    G --> J["Durable intent journal"]
    J --> E["Single MT5 order writer"]
    E --> C["Reconciliation"]
    C --> B
    L["Ollama analysis"] -. "унших" .-> R
```

Энэ бол **зорилтот архитектур**. Diagram-д байгаа бүх component хэрэгжсэн
гэсэн үг биш. Одоо risk gate-ийн offline математик, closed-bar hypothesis,
native data recorder-ийн source болон local inventory utility байна.

## Deterministic risk gate

Аливаа candidate-д fresh quote, account snapshot, signal, broker estimate
шаардана. Timestamp-ийг бодит UTC агшинд харьцуулна. Unknown authentication,
reconciliation, news, data status байвал зөвшөөрөхгүй. Эдгээр flag-ийг өнөөгийн
код өөрөө шалгаж баталгаажуулдаггүй; ирээдүйн adapter-ын үүрэг.

Available budget нь per-trade, portfolio, daily, weekly, high-water үлдсэн
эрсдэлийн хамгийн бага утга. Одоогийн equity-гээс stop хүртэл үлдсэн open risk,
pending risk, fee, slippage reserve-ийг тооцно. Lot-ийг зөвшөөрөгдсөн алхамд
доош тоймлоно; minimum lot хүргэхийн тулд эрсдэлийг өсгөхгүй.

Cashflow-adjusted equity baseline, pending margin reservation, current
remaining-to-stop risk нь зөв байх ёстой. Энгийн `seen_signal_ids` set нь
process restart давсан idempotency биш. Production шатанд append-only intent
journal, broker request/result reconciliation, нэг writer-ийн ownership,
stale state дээр restart зогсоох шалгалт шаардлагатай.

## Strategy ба давтамж

Анхны судлах дүрэм: өмнөх 20 хаагдсан M15 bar-ын breakout, хаагдсан H1
close/EMA50/EMA200 чиглэл. EMA нь SMA seed-тэй, TR14 нь simple mean бөгөөд
Wilder ATR-тай автоматаар ижил гэж үзэхгүй. Stop distance 1.5×TR14,
gross target 1.5×stop distance.

Өдөрт 0–3 оролт гэдэг нь portfolio cap. Орлогын зорилт биелүүлэхийн тулд
trade хүчээр нээхгүй. Session, мэдээний exclusion, holding-time exit,
rollover/weekend cut-off одоогоор хэрэгжээгүй. Actual spread, commissions,
swap, slippage, latency, lot floor-ын дараах үр дүнгээр дүрмийг үнэлнэ.

## Ollama-ийн үүрэг

LLM-д log тайлбарлах, судалгааны үр дүнг хураангуйлах, кодын review хийх
үүрэг өгч болно. Ийм service доголдсон үед trade writer-ийн эрх нэмэгдэхгүй.
LLM санал нь тодорхой шалгасан strategy/model version-ийг орлохгүй.

Trade filter хэрэгтэй бол label leakage-гүй, chronological train/validation/
untouched holdout бүхий supervised загварыг AI-гүй baseline-тай харьцуулна.
Үр дүнг net expectancy, drawdown, turnover, calibration, costs болон
perturbation sensitivity-гаар үнэлнэ. Model суусан эсвэл том параметртэй
байх нь эдгээр шалгалтыг давсан гэсэн баримт биш.

Local inventory utility зөвхөн `GET /api/version`, `GET /api/tags` metadata
уншина. Inference adapter, prompt pipeline, model selection хэрэгжээгүй.

## Дараагийн хэрэгжүүлэлтийн дараалал

| Шат | Нэвтрэх нотолгоо | Гарах шалгалт |
|---|---|---|
| Broker specification | Legal entity, plan, EA permission, symbol metadata | Account currency, unit/lot, margin, fees баталгаажсан |
| Data pipeline | Native recorder compile ба sample audit; historical offset table | UTC close bars, duplicate/gap report, input/output hashes |
| Execution simulator | Bid/ask coverage, cost model, fill policy | No lookahead, realistic next-quote fill, ambiguous bar rejection |
| Strategy validation | Chronological splits, locked candidate budget | Costs/stress-adjusted out-of-sample evidence |
| Demo execution | Durable state, reconciliation, one writer | Restart, disconnect, duplicate-order, partial-fill шалгалт |
| Limited LIVE review | Өмнөх gate-үүдийн нотолгоо, хөрөнгө ба drawdown cap | Хэрэглэгчийн тусдаа зөвшөөрөл |

Брокерын цагийн mapping батлагдаагүй үед normalizer offset таахгүй. MT5
terminal restart/MFA шаардлагыг broker-specific acceptance test-д оруулна.
Нэвтрэх эрх хадгалагдахгүй орчинд тасралтгүй автомат ажиллагаа амлахгүй.

## Анхдагч техникийн эх сурвалж

- [MQL5 OrderSend](https://www.mql5.com/en/docs/trading/ordersend)
- [MQL5 ONNX](https://www.mql5.com/en/docs/onnx)
- [Ollama local model metadata](https://docs.ollama.com/api/tags)
- [Ollama API specification](https://github.com/ollama/ollama/blob/main/docs/api.md)
- [Python datetime semantics](https://docs.python.org/3/library/datetime.html)

Тухайн API-ийн баримт нь энэ repository түүнийг хэрэгжүүлсэн эсвэл native
runtime шалгалт давсан гэсэн нотолгоо биш.
