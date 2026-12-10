ReadOnlyMarketRecorder v0.1
==========================

ТӨЛӨВ: NOT_COMPILED / NOT_RUN.
Энэ эх кодыг MetaEditor-аар compile хийгээгүй, MT5 дээр ажиллуулаагүй.
Энэ нь зах зээлийн өгөгдөл бичигч; trade bot, signal engine, paper trading
симулятор, ашигтай стратеги эсвэл дууссан backtest биш.

Зориулалт
---------
Chart-д байгаа symbol-ийн өмнө хаагдсан M15 болон H1 bar-уудыг CSV-д
хуулж, timer ажиллах бүрт шинээр хаагдсан bar ба хамгийн сүүлийн bid/ask
quote-ийн sample бичнэ. Шинэ захиалга, position өөрчлөх/хаах, API/DLL/WebRequest,
дансны нэр/дугаар/үлдэгдэл/нууц үг унших, файл устгах үйлдэл эх кодод байхгүй.
Дансаа нээх, terminal-д login хийх, chart-д автоматаар attach хийхгүй.

Эх код зөвхөн terminal-ийн зах зээлийн өгөгдлийг уншиж, шинэ локал файлуудад
бичнэ. SYMBOL_ORDER_MODE зэрэг нэр нь захиалгын боломжийн metadata болохоос
захиалга үүсгэх үйлдэл биш.

Гарах файлууд
-------------
Terminal-ийн File > Open Data Folder > MQL5 > Files > ReadOnlyMarketRecorder
дотор symbol, source time, monotonic counters, chart instance ба attempt-аас
бүрдэх шинэ нэрээр гурван CSV үүснэ. Дансны дугаар файлын нэрд орохгүй.

1. *_bars.csv
   datetime_broker,open,high,low,close,tick_volume,spread_points,timeframe,symbol

   datetime_broker нь YYYY-MM-DD HH:MM:SS хэлбэрийн broker-clock bar OPEN time.
   Зөвхөн хаагдсан bar экспортолно. M15 ба H1 мөр нэг файлд байна; эхлээд
   M15 түүх, дараа H1 түүх бичигдэх тул файл бүхэлдээ цагийн дарааллаар
   эрэмбэлэгдээгүй. Offline уншигч (symbol,timeframe)-ээр бүлэглэж,
   datetime_broker-оор эрэмбэлэх ёстой. Түлхүүр нь эдгээр гурван талбар.

2. *_quote_samples.csv
   datetime_broker,time_msc_raw,bid,ask,last,volume,flags,
   sampled_broker_estimate,quote_age_seconds_estimate,spread_points,symbol

   Энэ бол timer-ийн SAMPLE; бүрэн tick history биш. Default 10 секундийн
   хоорондын tick-уудыг цуглуулахгүй, тасалдлын үеийн quote-уудыг нөхөхгүй.
   SymbolInfoTick-ийн сүүлийн quote хэвээр байвал ижил quote дахин бичигдэнэ.
   Хаалттай зах зээлд хуучин quote бичигдэж болно: age ба raw timestamp-ыг шалга.
   sampled_broker_estimate нь TimeTradeServer()-ийн тооцсон цаг; terminal/PC
   clock-оос хамаарна. Age=-1 нь clock зөрүүтэй/үнэлэх боломжгүй гэсэн утгатай.
   Forex-д last, volume нь 0 байж болно. Bid/ask нь эерэг, ask>=bid байх ёстой.

3. *_metadata.csv
   key,value

   Schema/source time, terminal build, тохиргоо, symbol precision/contract/lot
   хэмжээ, stop/freeze level, execution/filling/order/margin flags,
   base/profit/margin currencies, pause/resume/stop мэдээлэл хадгална.
   Нэг key давтагдаж болно; lifecycle event-уудыг CSV мөрийн дарааллаар хадгал.
   Symbol specification нь ажиллуулж эхлэх үеийн snapshot; түүхэн нөхцөл биш.
   Commission, swap, account leverage, account margin, execution slippage,
   мэдээний calendar, broker нэр/серверийн timezone-ыг энэ recorder хэмжихгүй.

Хэлбэр: UTF-8, comma delimiter, CRLF newline. String талбарууд CSV quoting-той.
FileOpen нь FILE_READ|FILE_WRITE ашиглаж байгаа тул existing contents-ыг
тэглэж дарж бичихгүй. Үүнээс өмнө нэр давхцсан эсэхийг шалгаж, нээсний дараа
nonempty файл байвал хүрэхгүй хаана. File sharing болон FILE_REWRITE ашиглаагүй.
MQL5 нь atomic create-new-only flag өгөхгүй: онцгой зэрэгцсэн empty-file race-г
энэ API дангаараа баталгаатай ялгахгүй. Unique нэр ба exclusive handle нь үүний
эрсдэлийг бууруулна; nonempty existing bytes-ыг overwrite хийх код байхгүй.
Алдаа гарвал дутуу шинээр үүссэн файл үлдэж болно; түүнийг устгахгүй.

Цаг ба өгөгдлийн хязгаар
-----------------------
UTC/JST conversion хийгээгүй. CSV-д Z нэмж UTC гэж ойлгож болохгүй.
Broker-ийн бодит timezone болон DST mapping-ийг тусад нь баталгаажуулж байж
news, sessions, бусад өгөгдөлтэй нэгтгэнэ. Түүхийн bar spread нь тухайн bar-ын
terminal MqlRates spread_points бөгөөд минут доторх бодит spread-ийн бүрэн
цуваа биш. Tick volume нь төвлөрсөн FX зах зээлийн бодит нийт volume биш.
Эдгээр файлуудаар дангаар нь realistic execution backtest батлах боломжгүй.

Default ба хязгаар
------------------
InpM15HistoryBars=5000; 1..50000.
InpH1HistoryBars=5000; 1..50000.
InpTimerSeconds=10; 1..3600.
InpMaxCatchupBarsPerTimeframe=1000; 1..5000.
InpMaxQuoteSamples=100000; 1..1000000.

Эхлэхдээ хоёр timeframe дээр хүссэн бүх closed bar байвал л файл бичиж эхэлнэ.
History татагдаж дуусаагүй бол эхлэхгүй; chart/history-г бэлэн болгож эсвэл
requested count-ыг багасгаад дахин attach хийнэ. Автоматаар дутуу түүхийг
бүрэн мэт хадгалахгүй. Bar rollover-той давхцвал мөн дахин эхлүүлэх шаардлага
гарч болно.

Timer дээр quote/series байхгүй бол тухайн мөчлөгт data rows бичихгүй,
watermark-уудыг хэвээр хадгалж, дараагийн timer дээр дахин шалгана. Connection
сэргэхэд хамгийн сүүлд бичсэн bar-аас хойших broker-д байгаа bar-уудыг
CopyRates(datetime range)-аар нөхнө. Нэг timeframe дээр нэг мөчлөгийн ажил
configured cap-аас хэтрэхгүй. Урт backlog хэд хэдэн мөчлөгт нөхөгдөнө.
Weekend болон брокерын түүхэнд угаасаа байхгүй bar-ыг зохиож бөглөхгүй.
Өмнөх watermark түүхээс олдохгүй бол зогсонги байдалд үлдэж, шалтгааныг log-д
харуулна; хамгийн шинэ bar руу үсэрч завсрын өгөгдлийг чимээгүй алгасахгүй.

Disk/write/flush error эсвэл quote sample-ийн хязгаарт хүрвэл timer зогсож,
handle-ууд хаагдана. Quote limit хүрэх нь бусад history backlog-ыг заавал
бүрэн нөхсөн гэсэн үг биш. Metadata-ийн watermark ба мөрийн тоог шалга.
Дахин attach хийхэд шинэ файлууд үүснэ; өмнөх файлуудыг resume/overwrite
хийхгүй. Өөр capture session-уудын давхардлыг offline шатанд илрүүлнэ.
OnDeinit бүх file handle-ыг хаана. Strategy Tester-д synthetic/mixed data-г
broker capture гэж андуурахгүй байлгахын тулд ажиллахаас татгалзана.

Дараагийн бодит шалгалт
----------------------
1. Broker-ын demo MT5 terminal-ийн MetaEditor дээр одоогийн build-аар compile
   хийж error/warning бүрийг шалгах. Compile амжилтыг одоо баталсан гэж үзэхгүй.
2. Chart-д гараар attach хийж, default-аас бага history count-тай CSV үүсэхийг
   шалгах. AutoTrading асаах шаардлагагүй; энэ код trade request байхгүй.
3. CSV-ийн header, encoding, мөрийн тоо, хаагдаагүй bar ороогүй эсэх,
   M15/H1 цаг, broker clock, symbol specification-ыг terminal-тай тулгах.
4. Timer тасалдах/connection сэргэхэд bar catchup, duplicate watermark,
   bar rollover ба genuine session gap-ыг шалгах. Эх кодын логик review-г
   эдгээр runtime туршилтын оронд тооцохгүй.
5. Existing nonempty файл хадгалагдах, invalid input/history байхгүй үед
   эхлэхгүй байх, sample limit дээр timer/handle хаагдахыг шалгах.
6. Дансны нэр, дугаар, credential гаралтад байхгүйг батлах.
7. Bar data болон sample quote-оор live ашигтай гэж дүгнэхгүй; broker-ын
   бүрэн bid/ask tick history, commission/swap ба execution evidence хэрэгтэй.

Албан ёсны API эх сурвалжууд (2026-12-11 JST-д судалсан)
-----------------------------------------------------
https://www.mql5.com/en/docs/series/copyrates
https://www.mql5.com/en/docs/series/ibarshift
https://www.mql5.com/en/docs/series/itime
https://www.mql5.com/en/docs/series/seriesinfointeger
https://www.mql5.com/en/docs/marketinformation/symbolinfotick
https://www.mql5.com/en/docs/constants/structures/mqlrates
https://www.mql5.com/en/docs/constants/structures/mqltick
https://www.mql5.com/en/docs/constants/environment_state/marketinfoconstants
https://www.mql5.com/en/docs/files/fileopen
https://www.mql5.com/en/book/common/files/files_open_close
https://www.mql5.com/en/docs/files/filewrite
https://www.mql5.com/en/docs/files/fileflush
https://www.mql5.com/en/docs/eventfunctions/eventsettimer
https://www.mql5.com/en/docs/eventfunctions/eventkilltimer
https://www.mql5.com/en/docs/dateandtime/timetradeserver

Статик шалгалт нь compile эсвэл broker runtime test биш. Үндсэн Python
тооцоолуурын passing tests-ийг энэ MQL5 эх кодод хамааруулж болохгүй.
