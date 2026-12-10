# Development instructions

- Хэрэглэгчтэй Монгол хэлээр, тодорхой харилц.
- Одоогийн repository нь offline research prototype. Ашиг, backtest,
  broker connection, native compilation, deployment-ийг нотолгоогүй бүү зарла.
- Бодит захиалга, LIVE activation, broker credential ашиглахын өмнө хэрэглэгчийн
  тусдаа тодорхой зөвшөөрөл болон шаардлагатай хамгаалалтын шалгалт хэрэгтэй.
- Одоо байгаа код, өгөгдөл, тохиргоог зөвшөөрөлгүй устгахгүй. Өөрчлөлтийг
  тусгаарлаж, алдаа зассан шалтгаан болон шалгалтын үр дүнг тэмдэглэ.
- Risk болон signal module нь network, broker order API-гүй байна.
  can_send_orders=False invariant-ийг хадгал.
- Ollama diagnostic зөвхөн loopback metadata уншина. Inference, service start,
  model pull болон broker execution рүү далд холбоос нэмэхгүй.
- LLM output нь broker order эсвэл risk limit өөрчлөх эрх болохгүй.
- Public source-д credentials, account identity, хувийн report, model/skill
  inventory, raw broker capture, runtime log бүү commit хий.
- Бодит алдааг хамарсан regression tests бич. Root-оос
  `python -B -m unittest discover -s tests -v` ажиллуулж, гүйцэтгээгүй
  Windows/MT5/model runtime шалгалтыг тусад нь UNKNOWN/NOT_RUN гэж тэмдэглэ.
- Synthetic Monte Carlo-г market backtest гэж нэрлэхгүй. Өөрчлөгдөөгүй
  том тооцоог шаардлагагүйгээр дахин ажиллуулахгүй.
