# quant-bot-v2

MT5 forex системийн **offline судалгаа, эрсдэлийн тооцоолуур, signal hypothesis**.
Энэ repository-д бодит захиалга явуулах executor байхгүй. Ашигтай стратеги
батлагдаагүй, бодит broker history дээр backtest хийгдээгүй.

## Одоогийн хэрэгжүүлэлт

| Хэсэг | Юу хийдэг | Хязгаар |
|---|---|---|
| `risk_engine.py` | Decimal sizing, risk budget, lot step, margin, freshness, duplicate policy | Зөвхөн simulation; caller-ын өгөгдлийг брокертой тулгахгүй |
| `strategy.py` | Хаагдсан M15 breakout, H1 EMA50/200, TR14 stop distance | Судлах дүрэм; fill, exit, PnL тооцохгүй |
| `risk_demo.py` | Зохиомол данс, ханш дээр эрсдэлийн жишээ | Бодит MT5 данстай холбогдохгүй |
| `mt5/ReadOnlyMarketRecorder.mq5` | M15/H1 бар, symbol metadata, timer quote sample бичих source | **NOT_COMPILED / NOT_RUN**; бүрэн tick stream биш |
| `tools/local_inventory.py` | Ажиллуулсан орчны Ollama version/model metadata, skill нэрсийг уншина | Зөвхөн localhost GET; model ажиллуулахгүй |
| `research/` | Нөхцөлт expectancy, Wilson interval, synthetic Monte Carlo | Зах зээлийн backtest биш |

`Decision.can_send_orders` болон `SignalDecision.can_send_orders` үргэлж `False`.
`APPROVED_SIMULATION` нь бодит захиалга хийх зөвшөөрөл биш.

## Ажиллуулах

Python 3.11+ зорилтот хувилбар. Standard library ашиглана; `pip install`
шаардлагагүй. Тестийг repository-ийн үндсэн хавтсаас ажиллуулна:

```bash
python -B -m unittest discover -s tests -v
python -B risk_demo.py
```

Зохиомол жишээний хүлээгдэх үр дүн: `volume=0.05`, `all_in_risk=1050 JPY`,
`margin_required=30000 JPY`, `can_send_orders=false`. Энэ нь ашиг, ханш,
брокерын гэрээний хэмжээний баталгаа биш.

CI нь Linux дээр Python 3.11, 3.12; Windows дээр Python 3.12 гэсэн matrix-тай.
Аль хувилбар бодитоор тэнцсэнийг тухайн commit-ийн Actions run-аас харна.

## Эхний эрсдэлийн бодлого

| Хэмжүүр | Default |
|---|---:|
| Нэг оролтын тооцоолсон эрсдэл | Equity-ийн 0.25% |
| Нээлттэй болон pending үлдсэн эрсдэл | 0.50% |
| Өдрийн equity алдагдлын босго | 1.00% |
| Долоо хоногийн босго | 2.00% |
| High-water drawdown босго | 5.00% |
| Өдрийн нийт оролтын дээд тоо | 3 |
| Position болон pending slot | 1 |
| Дараалсан алдагдлын босго | 3 |

Эдгээр нь судлах анхны policy утгууд. Өдөр бүр 3 удаа trade хийх зорилт биш:
тохирох нөхцөлгүй өдөр **0 оролт** байна. Stop нь gap/slippage-ийн алдагдлыг
баталгаатай хязгаарладаггүй. Equity baseline-ууд cashflow-adjusted байх ёстой.

## Ollama болон AI

Ollama суусан компьютер дээр:

```bash
python -B tools/local_inventory.py
```

Энэ нь зөвхөн ажиллуулсан компьютерийн мэдээллийг харуулна. Cloud орчинд
ажиллуулсан үр дүн нь өөр PC дээрх суулгалтыг илэрхийлэхгүй. Diagnostic нь
Ollama service асаахгүй, model татахгүй, inference хийхгүй, файл хадгалахгүй.
Гаралтыг repository-д commit хийхгүй.

AI ашиглах эхний санал: судалгааны тэмдэглэл, алдааны тайлбар, гүйлгээгүй
ажиллагааны log analysis. Model-д order permission, risk limit өөрчлөх эрх
өгөхгүй. Статистик AI filter нэмэх бол costs орсон chronological holdout дээр
AI-гүй baseline-тай харьцуулж байж шийднэ. AI adapter одоогоор хэрэгжээгүй.

## Өгөгдлийн зааг

Recorder нь broker-clock **OPEN** timestamp гаргана. Strategy нь баталгаажсан
UTC **CLOSE** timestamp хүлээн авна. Historical offset/DST mapping болон
timeframe duration ашиглан хөрвүүлэх шаардлагатай; raw цагт `Z` нэмэх нь
хөрвүүлэлт биш. Одоогоор хоёр хэсгийг автоматаар холбосон pipeline байхгүй.

## Баримт бичиг

- [Архитектур ба дараагийн шат](docs/ARCHITECTURE_MN.md)
- [Локал орчныг шалгах](docs/LOCAL_ENVIRONMENT_MN.md)
- [Шалгалтын төлөв](docs/VALIDATION.md)
- [MT5 recorder-ийн заавар](mt5/README_MN.txt)
- [Өгөгдлийн гэрээ](dataset_contract.json)

Broker/legal entity, account plan, бодит зардал, түүхэн өгөгдөл тодорхой
болсны дараа native compile, cost-aware backtest, demo forward шалгалтыг
хийнэ. LIVE activation нь тусдаа тодорхой зөвшөөрөл, хамгаалалтын шалгалттай.
