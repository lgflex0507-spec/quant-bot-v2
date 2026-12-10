// ReadOnlyMarketRecorder v0.1 — market data only.
// Delivery status: NOT_COMPILED / NOT_RUN in MetaEditor or MetaTrader 5.
// This source has no trading, account-identity, network, DLL, or deletion APIs.
// Broker clock values are preserved; no UTC/JST conversion is inferred.
#property strict
#property version   "0.10"
#property description "Read-only M15/H1 closed bars and timer-sampled quotes. No trades."

input int InpM15HistoryBars=5000;             // 1..50000 closed bars
input int InpH1HistoryBars=5000;              // 1..50000 closed bars
input int InpTimerSeconds=10;                // 1..3600 seconds; quotes are SAMPLES
input int InpMaxCatchupBarsPerTimeframe=1000; // 1..5000 per timer event
input int InpMaxQuoteSamples=100000;         // 1..1000000; recording then stops

int g_bars=INVALID_HANDLE;
int g_quotes=INVALID_HANDLE;
int g_meta=INVALID_HANDLE;
int g_digits=0;
double g_point=0.0;
datetime g_last_m15=0;
datetime g_last_h1=0;
long g_bar_rows=0;
long g_quote_rows=0;
bool g_halted=false;
bool g_paused=false;
string g_prefix="";
string g_error="";

string CsvCell(const string value)
  {
   string escaped=value;
   StringReplace(escaped,"\"","\"\"");
   return "\""+escaped+"\"";
  }

string BrokerTime(const datetime value)
  {
   if(value<=0) return "";
   string output=TimeToString(value,TIME_DATE|TIME_SECONDS);
   StringReplace(output,".","-");
   return output; // Deliberately has no Z or timezone suffix.
  }

string SafeFilenamePart(const string value)
  {
   string result="";
   int length=StringLen(value);
   if(length>40) length=40;
   for(int i=0;i<length;i++)
     {
      ushort c=StringGetCharacter(value,i);
      if((c>='a' && c<='z') || (c>='A' && c<='Z') ||
         (c>='0' && c<='9') || c=='_' || c=='-')
         result+=StringSubstr(value,i,1);
      else
         result+="_";
     }
   return result;
  }

bool WriteSucceeded(const uint bytes,const string context)
  {
   int error=GetLastError();
   if(bytes==0 || error!=0)
     {
      g_error=context+"; file error="+IntegerToString(error);
      return false;
     }
   return true;
  }

bool Meta(const string key,const string value)
  {
   ResetLastError();
   uint bytes=FileWrite(g_meta,CsvCell(key),CsvCell(value));
   return WriteSucceeded(bytes,"metadata write");
  }

void CloseFiles()
  {
   if(g_bars!=INVALID_HANDLE) { FileClose(g_bars); g_bars=INVALID_HANDLE; }
   if(g_quotes!=INVALID_HANDLE) { FileClose(g_quotes); g_quotes=INVALID_HANDLE; }
   if(g_meta!=INVALID_HANDLE) { FileClose(g_meta); g_meta=INVALID_HANDLE; }
  }

bool FlushOne(const int handle)
  {
   if(handle==INVALID_HANDLE) return true;
   ResetLastError();
   FileFlush(handle);
   int error=GetLastError();
   if(error!=0)
     {
      g_error="file flush error="+IntegerToString(error);
      return false;
     }
   return true;
  }

bool FlushAll()
  {
   return FlushOne(g_bars) && FlushOne(g_quotes) && FlushOne(g_meta);
  }

void Halt(const string reason)
  {
   if(g_halted) return;
   g_halted=true;
   EventKillTimer();
   Print("READ_ONLY_RECORDER halted: ",reason);
   if(g_meta!=INVALID_HANDLE)
     {
      Meta("halt_reason",reason);
      Meta("bar_rows_written",IntegerToString(g_bar_rows));
      Meta("quote_rows_written",IntegerToString(g_quote_rows));
     }
   FlushAll();
   CloseFiles();
  }

// Opening READ|WRITE preserves existing contents, unlike WRITE alone.
// File existence and size are checked; no sharing or overwrite flags are used.
int OpenNewCsv(const string filename)
  {
   if(FileIsExist(filename))
     {
      g_error="name already exists; untouched: "+filename;
      return INVALID_HANDLE;
     }
   ResetLastError();
   int handle=FileOpen(filename,FILE_READ|FILE_WRITE|FILE_CSV|FILE_ANSI,',',CP_UTF8);
   if(handle==INVALID_HANDLE)
     {
      g_error="cannot create output; error="+IntegerToString(GetLastError());
      return INVALID_HANDLE;
     }
   ResetLastError();
   ulong existing_size=FileSize(handle);
   int size_error=GetLastError();
   if(size_error!=0 || existing_size!=0)
     {
      FileClose(handle);
      g_error="nonempty or unreadable file refused; contents preserved";
      return INVALID_HANDLE;
     }
   return handle;
  }

bool OpenFiles()
  {
   string token=IntegerToString((long)TimeCurrent())+"_"+
                IntegerToString((long)GetTickCount64())+"_"+
                IntegerToString(ChartID())+"_"+
                IntegerToString((long)GetMicrosecondCount());
   for(int attempt=0;attempt<20;attempt++)
     {
      string candidate="ReadOnlyMarketRecorder\\"+SafeFilenamePart(_Symbol)+"_"+
                       token+"_"+IntegerToString(attempt);
      if(FileIsExist(candidate+"_bars.csv") ||
         FileIsExist(candidate+"_quote_samples.csv") ||
         FileIsExist(candidate+"_metadata.csv")) continue;
      g_prefix=candidate;
      g_bars=OpenNewCsv(g_prefix+"_bars.csv");
      if(g_bars==INVALID_HANDLE) return false;
      g_quotes=OpenNewCsv(g_prefix+"_quote_samples.csv");
      if(g_quotes==INVALID_HANDLE) return false;
      g_meta=OpenNewCsv(g_prefix+"_metadata.csv");
      if(g_meta==INVALID_HANDLE) return false;
      ResetLastError();
      if(!WriteSucceeded(FileWrite(g_bars,"datetime_broker","open","high","low",
         "close","tick_volume","spread_points","timeframe","symbol"),"bar header")) return false;
      ResetLastError();
      if(!WriteSucceeded(FileWrite(g_quotes,"datetime_broker","time_msc_raw","bid",
         "ask","last","volume","flags","sampled_broker_estimate",
         "quote_age_seconds_estimate","spread_points","symbol"),"quote header")) return false;
      ResetLastError();
      if(!WriteSucceeded(FileWrite(g_meta,"key","value"),"metadata header")) return false;
      return true;
     }
   g_error="could not allocate a fresh output name";
   return false;
  }

bool ReadDoubleSpec(const ENUM_SYMBOL_INFO_DOUBLE property,const string key,
                    const bool strictly_positive=false)
  {
   double value=0.0;
   ResetLastError();
   if(!SymbolInfoDouble(_Symbol,property,value) || !MathIsValidNumber(value) ||
      (strictly_positive && value<=0.0))
     {
      g_error="missing or invalid symbol specification: "+key;
      return false;
     }
   return Meta(key,DoubleToString(value,16));
  }

bool ReadIntegerSpec(const ENUM_SYMBOL_INFO_INTEGER property,const string key)
  {
   long value=0;
   ResetLastError();
   if(!SymbolInfoInteger(_Symbol,property,value))
     {
      g_error="missing integer specification: "+key;
      return false;
     }
   return Meta(key,IntegerToString(value));
  }

bool ReadStringSpec(const ENUM_SYMBOL_INFO_STRING property,const string key)
  {
   string value="";
   ResetLastError();
   if(!SymbolInfoString(_Symbol,property,value) || StringLen(value)==0)
     {
      g_error="missing currency specification: "+key;
      return false;
     }
   return Meta(key,value);
  }

bool WriteMetadata()
  {
   if(!Meta("schema_version","read_only_market_recorder_v0.1") ||
      !Meta("source","MT5 terminal CopyRates and SymbolInfoTick") ||
      !Meta("data_environment","broker_terminal; Strategy Tester is refused") ||
      !Meta("symbol",_Symbol) ||
      !Meta("created_datetime_broker",BrokerTime(TimeCurrent())) ||
      !Meta("timestamp_timezone","broker clock; UTC offset and DST NOT VERIFIED") ||
      !Meta("timestamp_conversion","NONE; do not append Z or assume UTC") ||
      !Meta("bar_timestamp_meaning","bar open time; only closed bars exported") ||
      !Meta("quote_timestamp_meaning","raw MqlTick time and time_msc; timezone unconverted") ||
      !Meta("sampled_time_meaning","TimeTradeServer estimate; depends on terminal/local clock") ||
      !Meta("quote_collection","timer samples; NOT complete tick history") ||
      !Meta("historical_spread","MqlRates spread in points; not an intrabar spread series") ||
      !Meta("history_completeness","requested bars checked; source-history gaps not repaired") ||
      !Meta("symbol_specs_scope","current startup snapshot; not historical contract specifications") ||
      !Meta("account_information","not collected") ||
      !Meta("m15_history_bars_requested",IntegerToString(InpM15HistoryBars)) ||
      !Meta("h1_history_bars_requested",IntegerToString(InpH1HistoryBars)) ||
      !Meta("timer_seconds",IntegerToString(InpTimerSeconds)) ||
      !Meta("catchup_cap_per_timeframe",IntegerToString(InpMaxCatchupBarsPerTimeframe)) ||
      !Meta("max_quote_samples",IntegerToString(InpMaxQuoteSamples)) ||
      !Meta("terminal_build",IntegerToString(TerminalInfoInteger(TERMINAL_BUILD)))) return false;

   if(!ReadDoubleSpec(SYMBOL_POINT,"point",true) ||
      !ReadDoubleSpec(SYMBOL_TRADE_TICK_SIZE,"tick_size",true) ||
      !ReadDoubleSpec(SYMBOL_TRADE_CONTRACT_SIZE,"contract_size",true) ||
      !ReadDoubleSpec(SYMBOL_VOLUME_MIN,"volume_min",true) ||
      !ReadDoubleSpec(SYMBOL_VOLUME_MAX,"volume_max",true) ||
      !ReadDoubleSpec(SYMBOL_VOLUME_STEP,"volume_step",true) ||
      !ReadDoubleSpec(SYMBOL_VOLUME_LIMIT,"volume_limit") ||
      !ReadDoubleSpec(SYMBOL_MARGIN_INITIAL,"margin_initial") ||
      !ReadDoubleSpec(SYMBOL_MARGIN_MAINTENANCE,"margin_maintenance") ||
      !ReadDoubleSpec(SYMBOL_MARGIN_HEDGED,"margin_hedged") ||
      !ReadIntegerSpec(SYMBOL_DIGITS,"digits") ||
      !ReadIntegerSpec(SYMBOL_TRADE_STOPS_LEVEL,"stops_level_points") ||
      !ReadIntegerSpec(SYMBOL_TRADE_FREEZE_LEVEL,"freeze_level_points") ||
      !ReadIntegerSpec(SYMBOL_TRADE_CALC_MODE,"trade_calc_mode_raw") ||
      !ReadIntegerSpec(SYMBOL_TRADE_MODE,"trade_mode_raw") ||
      !ReadIntegerSpec(SYMBOL_TRADE_EXEMODE,"execution_mode_raw") ||
      !ReadIntegerSpec(SYMBOL_FILLING_MODE,"filling_mode_flags") ||
      !ReadIntegerSpec(SYMBOL_ORDER_MODE,"order_mode_flags") ||
      !ReadIntegerSpec(SYMBOL_MARGIN_HEDGED_USE_LEG,"margin_hedged_use_leg") ||
      !ReadIntegerSpec(SYMBOL_SPREAD_FLOAT,"spread_float") ||
      !ReadIntegerSpec(SYMBOL_CHART_MODE,"chart_price_mode_raw") ||
      !ReadStringSpec(SYMBOL_CURRENCY_BASE,"currency_base") ||
      !ReadStringSpec(SYMBOL_CURRENCY_PROFIT,"currency_profit") ||
      !ReadStringSpec(SYMBOL_CURRENCY_MARGIN,"currency_margin")) return false;
   return true;
  }

bool ValidateRates(const MqlRates &rates[],const int count,const datetime after,
                   const datetime current_bar_open)
  {
   datetime previous=after;
   for(int i=0;i<count;i++)
     {
      if(rates[i].time<=previous || rates[i].time>=current_bar_open ||
         !MathIsValidNumber(rates[i].open) || !MathIsValidNumber(rates[i].high) ||
         !MathIsValidNumber(rates[i].low) || !MathIsValidNumber(rates[i].close) ||
         rates[i].open<=0.0 || rates[i].low<=0.0 ||
         rates[i].high<rates[i].low || rates[i].open>rates[i].high ||
         rates[i].open<rates[i].low || rates[i].close>rates[i].high ||
         rates[i].close<rates[i].low || rates[i].spread<0 || rates[i].tick_volume<0)
        {
         g_error="invalid, duplicate, out-of-order, or unclosed bar; no invented replacement";
         return false;
        }
      previous=rates[i].time;
     }
   return true;
  }

bool InitialRates(const ENUM_TIMEFRAMES timeframe,const int requested,MqlRates &rates[])
  {
   ArraySetAsSeries(rates,false);
   datetime current=iTime(_Symbol,timeframe,0);
   ResetLastError();
   int copied=CopyRates(_Symbol,timeframe,1,requested,rates);
   long synchronized=0;
   if(copied!=requested || current<=0 ||
      !SeriesInfoInteger(_Symbol,timeframe,SERIES_SYNCHRONIZED,synchronized) ||
      synchronized==0 || iTime(_Symbol,timeframe,0)!=current)
     {
      g_error="history not ready or bar rollover: "+EnumToString(timeframe)+
              "; requested="+IntegerToString(requested)+" copied="+IntegerToString(copied)+
              "; load history and reattach; no partial initial history accepted";
      return false;
     }
   return ValidateRates(rates,copied,0,current);
  }

bool CatchupRates(const ENUM_TIMEFRAMES timeframe,const datetime watermark,MqlRates &rates[])
  {
   ArrayResize(rates,0);
   ArraySetAsSeries(rates,false);
   long synchronized=0;
   datetime current=iTime(_Symbol,timeframe,0);
   if(current<=0 || !SeriesInfoInteger(_Symbol,timeframe,SERIES_SYNCHRONIZED,synchronized) ||
      synchronized==0)
     {
      g_error="series unavailable: "+EnumToString(timeframe);
      return false;
     }
   int anchor_shift=iBarShift(_Symbol,timeframe,watermark,true);
   if(anchor_shift<1)
     {
      g_error="last exported bar no longer in synchronized history: "+EnumToString(timeframe);
      return false;
     }
   int pending=anchor_shift-1;
   if(pending==0) return true;
   int take=pending;
   if(take>InpMaxCatchupBarsPerTimeframe) take=InpMaxCatchupBarsPerTimeframe;
   datetime from=iTime(_Symbol,timeframe,anchor_shift-1);
   datetime through=iTime(_Symbol,timeframe,anchor_shift-take);
   if(from<=watermark || through<from || through>=current)
     {
      g_error="catchup range unavailable: "+EnumToString(timeframe);
      return false;
     }
   ResetLastError();
   int copied=CopyRates(_Symbol,timeframe,from,through,rates);
   if(copied!=take || iTime(_Symbol,timeframe,0)!=current ||
      !SeriesInfoInteger(_Symbol,timeframe,SERIES_SYNCHRONIZED,synchronized) || synchronized==0)
     {
      g_error="catchup incomplete or bar rollover: "+EnumToString(timeframe);
      return false;
     }
   if(rates[0].time!=from || rates[copied-1].time!=through)
     {
      g_error="catchup boundary mismatch: "+EnumToString(timeframe);
      return false;
     }
   return ValidateRates(rates,copied,watermark,current);
  }

bool WriteRates(const MqlRates &rates[],const string timeframe,datetime &watermark)
  {
   for(int i=0;i<ArraySize(rates);i++)
     {
      ResetLastError();
      uint bytes=FileWrite(g_bars,BrokerTime(rates[i].time),
         DoubleToString(rates[i].open,g_digits),DoubleToString(rates[i].high,g_digits),
         DoubleToString(rates[i].low,g_digits),DoubleToString(rates[i].close,g_digits),
         rates[i].tick_volume,rates[i].spread,CsvCell(timeframe),CsvCell(_Symbol));
      if(!WriteSucceeded(bytes,"bar row")) return false;
      watermark=rates[i].time;
      g_bar_rows++;
     }
   return true;
  }

bool ReadQuote(MqlTick &tick)
  {
   ResetLastError();
   if(!SymbolInfoTick(_Symbol,tick) || tick.time<=0 || tick.time_msc<=0 ||
      !MathIsValidNumber(tick.bid) || !MathIsValidNumber(tick.ask) ||
      !MathIsValidNumber(tick.last) || tick.bid<=0.0 || tick.ask<tick.bid)
     {
      g_error="valid bid/ask quote unavailable; this recorder expects forex-style positive quotes";
      return false;
     }
   return true;
  }

bool WriteQuote(const MqlTick &tick)
  {
   datetime sampled=TimeTradeServer();
   if(sampled<=0)
     {
      g_error="estimated broker sample time unavailable";
      return false;
     }
   long age=-1;
   if(sampled>=tick.time) age=(long)sampled-(long)tick.time;
   ResetLastError();
   uint bytes=FileWrite(g_quotes,BrokerTime(tick.time),tick.time_msc,
      DoubleToString(tick.bid,g_digits),DoubleToString(tick.ask,g_digits),
      DoubleToString(tick.last,g_digits),tick.volume,tick.flags,
      BrokerTime(sampled),age,DoubleToString((tick.ask-tick.bid)/g_point,6),CsvCell(_Symbol));
   if(!WriteSucceeded(bytes,"quote sample")) return false;
   g_quote_rows++;
   return true;
  }

void PauseCycle(const string reason)
  {
   if(g_paused) return;
   g_paused=true;
   Print("READ_ONLY_RECORDER paused: ",reason,"; watermarks retained; retry on timer.");
   if(!Meta("pause_reason",reason) || !FlushAll()) Halt(g_error);
  }

int OnInit()
  {
   g_halted=false;
   g_paused=false;
   g_last_m15=0;
   g_last_h1=0;
   g_bar_rows=0;
   g_quote_rows=0;
   g_error="";
   if(InpM15HistoryBars<1 || InpM15HistoryBars>50000 ||
      InpH1HistoryBars<1 || InpH1HistoryBars>50000 ||
      InpTimerSeconds<1 || InpTimerSeconds>3600 ||
      InpMaxCatchupBarsPerTimeframe<1 || InpMaxCatchupBarsPerTimeframe>5000 ||
      InpMaxQuoteSamples<1 || InpMaxQuoteSamples>1000000)
     {
      Print("READ_ONLY_RECORDER invalid input bounds; nothing started.");
      return INIT_PARAMETERS_INCORRECT;
     }
   if(MQLInfoInteger(MQL_TESTER))
     {
      Print("READ_ONLY_RECORDER refuses Strategy Tester: synthetic data must not appear as broker capture.");
      return INIT_FAILED;
     }
   if(!TerminalInfoInteger(TERMINAL_CONNECTED))
     {
      Print("READ_ONLY_RECORDER terminal disconnected; nothing started.");
      return INIT_FAILED;
     }
   long digits=0;
   if(!SymbolInfoInteger(_Symbol,SYMBOL_DIGITS,digits) || digits<0 || digits>16 ||
      !SymbolInfoDouble(_Symbol,SYMBOL_POINT,g_point) ||
      !MathIsValidNumber(g_point) || g_point<=0.0)
     {
      Print("READ_ONLY_RECORDER invalid price precision; nothing started.");
      return INIT_FAILED;
     }
   g_digits=(int)digits;
   MqlRates initial_m15[],initial_h1[];
   MqlTick tick={};
   if(!ReadQuote(tick) || !InitialRates(PERIOD_M15,InpM15HistoryBars,initial_m15) ||
      !InitialRates(PERIOD_H1,InpH1HistoryBars,initial_h1))
     {
      Print("READ_ONLY_RECORDER start refused: ",g_error);
      return INIT_FAILED;
     }
   if(!OpenFiles() || !WriteMetadata() ||
      !WriteRates(initial_m15,"M15",g_last_m15) ||
      !WriteRates(initial_h1,"H1",g_last_h1) || !WriteQuote(tick) || !FlushAll())
     {
      Halt(g_error);
      return INIT_FAILED;
     }
   ResetLastError();
   if(!EventSetTimer(InpTimerSeconds))
     {
      Halt("timer start failed; error="+IntegerToString(GetLastError()));
      return INIT_FAILED;
     }
   Print("READ_ONLY_RECORDER started; local output prefix: ",g_prefix,
         "; broker clock unchanged; timer quotes are samples.");
   return INIT_SUCCEEDED;
  }

void OnTimer()
  {
   if(g_halted) return;
   if(g_quote_rows>=InpMaxQuoteSamples)
     {
      Halt("configured quote sample limit reached; all files retained");
      return;
     }
   if(!TerminalInfoInteger(TERMINAL_CONNECTED))
     {
      PauseCycle("terminal disconnected");
      return;
     }
   MqlTick tick={};
   MqlRates m15[],h1[];
   // Validate both timeframes before writing either; no gaps are fabricated.
   if(!ReadQuote(tick) || !CatchupRates(PERIOD_M15,g_last_m15,m15) ||
      !CatchupRates(PERIOD_H1,g_last_h1,h1))
     {
      PauseCycle(g_error);
      return;
     }
   if(g_paused)
     {
      g_paused=false;
      Print("READ_ONLY_RECORDER resumed from retained bar watermarks.");
      if(!Meta("resume_datetime_broker",BrokerTime(TimeCurrent()))) { Halt(g_error); return; }
     }
   if(!WriteRates(m15,"M15",g_last_m15) || !WriteRates(h1,"H1",g_last_h1) ||
      !WriteQuote(tick) || !FlushAll()) Halt(g_error);
  }

void OnDeinit(const int reason)
  {
   EventKillTimer();
   if(g_meta!=INVALID_HANDLE)
     {
      Meta("deinit_reason_code",IntegerToString(reason));
      Meta("bar_rows_written",IntegerToString(g_bar_rows));
      Meta("quote_rows_written",IntegerToString(g_quote_rows));
      Meta("last_m15_datetime_broker",BrokerTime(g_last_m15));
      Meta("last_h1_datetime_broker",BrokerTime(g_last_h1));
     }
   FlushAll();
   CloseFiles();
  }
