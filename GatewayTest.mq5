//+------------------------------------------------------------------+
//| GatewayTest.mq5                                                  |
//| MT5 <-> ai_gateway.py <-> Telegram ulanishini signal kutmasdan    |
//| tekshiradigan skript. Robot yuboradigan so'rovlarning aynan o'zi  |
//| yuboriladi, natija Experts jurnaliga "[GWTEST]" belgisi bilan     |
//| yoziladi. Savdo ochmaydi, pozitsiyalarga tegmaydi.                |
//|                                                                  |
//| Ishlatish: MQL5\Scripts papkasiga qo'ying, F7 bilan kompilyatsiya |
//| qiling, grafikka tashlang (Navigator -> Scripts).                 |
//+------------------------------------------------------------------+
#property copyright "Madaminjon"
#property version   "1.00"
#property description "MT5 <-> AI gateway <-> Telegram ulanish sinovi (savdo ochmaydi)"
#property script_show_inputs

input string InpBaseUrl      = "http://127.0.0.1:8000"; // Gateway manzili (WebRequest ro'yxatiga SHUNI qo'shing)
input string InpSymbol       = "";                      // Simvol ("" = joriy grafik simvoli)
input string InpDirection    = "SELL";                  // Namuna yo'nalishi: BUY yoki SELL
input int    InpTimeoutMs    = 6000;                    // Kutish vaqti (ms). Robotdagi "AI kutish vaqti" bilan bir xil
input bool   InpSendEvaluate = true;                    // /evaluate: AI chaqiriladi, Telegramga TEST xabari boradi
input bool   InpSendEvent    = true;                    // /trade-event: Telegramga TEST xabari boradi
input bool   InpTestTelegram = true;                    // /test-telegram: Telegram ulanishini tekshiradi

struct GwSample
  {
   string            sym;
   string            dir;
   int               digits;
   double            point;
   int               spreadPts;
   double            entry;
   double            sl;
   double            tp1;
   double            tp3;
   double            fast;
   double            slow;
   double            rsi;
   double            atr;
   string            candles;
  };

int g_ok   = 0;
int g_fail = 0;

//+------------------------------------------------------------------+
//| JSON yordamchilari (robotdagi ExtractJsonString ning nusxasi)     |
//+------------------------------------------------------------------+
string ExtractJsonString(const string json, const string key)
  {
   string pattern = "\"" + key + "\":";
   int pos = StringFind(json, pattern);
   if(pos < 0)
      return "";
   pos += StringLen(pattern);
   while(pos < StringLen(json) && (StringGetCharacter(json, pos) == ' ' || StringGetCharacter(json, pos) == '\"'))
      pos++;
   int endPos = pos;
   while(endPos < StringLen(json))
     {
      ushort ch = StringGetCharacter(json, endPos);
      if(ch == '\"' || ch == ',' || ch == '}')
         break;
      endPos++;
     }
   return StringSubstr(json, pos, endPos - pos);
  }

// "key":[ ... ] orasidagi matn (masalan "groq","gemini"). Bo'sh massiv yoki kalit yo'q bo'lsa "".
string ExtractJsonArray(const string json, const string key)
  {
   string pattern = "\"" + key + "\":[";
   int pos = StringFind(json, pattern);
   if(pos < 0)
      return "";
   pos += StringLen(pattern);
   int endPos = StringFind(json, "]", pos);
   if(endPos < 0)
      return "";
   return StringSubstr(json, pos, endPos - pos);
  }

//+------------------------------------------------------------------+
//| Xato kodlari va natijani chiqarish                                |
//+------------------------------------------------------------------+
string ExplainError(const int err)
  {
   switch(err)
     {
      case 4014:
         return "WebRequest ruxsat etilmagan. MT5: Tools > Options > Expert Advisors > 'Allow WebRequest for listed URL' ga "
                + InpBaseUrl + " manzilini qo'shing, OK bosing va skriptni qayta ishga tushiring";
      case 5200:
         return "URL noto'g'ri yozilgan. InpBaseUrl ni tekshiring (masalan http://127.0.0.1:8000)";
      case 5201:
         return "Gateway ga ulanib bo'lmadi. ai_gateway.py ishlayaptimi? (start_gateway.bat), port 8000 bandmi?";
      case 5202:
         return "Vaqt tugadi. Gateway javob bermadi yoki kutish vaqti (InpTimeoutMs) juda qisqa";
      case 5203:
         return "So'rov bajarilmadi. Gateway oynasidagi logni ko'ring";
     }
   return "WebRequest xato kodi " + IntegerToString(err);
  }

void Report(const bool ok, const string text)
  {
   if(ok)
      g_ok++;
   else
      g_fail++;
   PrintFormat("[GWTEST]    %s %s", (ok ? "OK  " : "XATO"), text);
  }

//+------------------------------------------------------------------+
//| Bitta HTTP so'rov. true = 2xx javob. code = -1 bo'lsa err to'ldiriladi|
//+------------------------------------------------------------------+
bool Http(const string method, const string url, const string body,
          int &code, int &err, string &response, ulong &ms)
  {
   char data[], res[];
   string reqHeaders = "";
   string resHeaders = "";
   response = "";
   if(StringLen(body) > 0)
     {
      reqHeaders = "Content-Type: application/json\r\n";
      int len = StringToCharArray(body, data, 0, WHOLE_ARRAY, CP_UTF8);
      if(len > 0)
         ArrayResize(data, len - 1);
     }
   ResetLastError();
   ulong t0 = GetTickCount64();
   code = WebRequest(method, url, reqHeaders, InpTimeoutMs, data, res, resHeaders);
   err = GetLastError();
   ms = GetTickCount64() - t0;
   if(ArraySize(res) > 0)
      response = CharArrayToString(res, 0, WHOLE_ARRAY, CP_UTF8);
   return (code >= 200 && code < 300);
  }

// Muvaffaqiyatsiz so'rovning sababini jurnalga yozadi
void ExplainFailure(const int code, const int err, const string response)
  {
   if(code == -1)
     {
      PrintFormat("[GWTEST]       sabab: %s", ExplainError(err));
      return;
     }
   PrintFormat("[GWTEST]       gateway HTTP %d qaytardi. Javob: %s", code, StringSubstr(response, 0, 300));
   if(code == 422)
      Print("[GWTEST]       422 = so'rov maydonlari gateway talabiga mos emas (yuqoridagi javobda qaysi maydon ekani yozilgan)");
  }

// 4014 / 5200 / 5201 / 5202: keyingi qadamlar ham albatta yiqiladi
bool IsConnectionFatal(const int code, const int err)
  {
   return (code == -1 && (err == 4014 || err == 5200 || err == 5201 || err == 5202));
  }

//+------------------------------------------------------------------+
//| Namuna ma'lumotlarni to'plash (haqiqiy narx, spred va shamlardan)  |
//+------------------------------------------------------------------+
string TestTimeframe()
  {
   string t = EnumToString((ENUM_TIMEFRAMES)Period());
   StringReplace(t, "PERIOD_", "");
   return "TEST-" + t;
  }

bool CollectSample(GwSample &s)
  {
   string sym = InpSymbol;
   StringTrimLeft(sym);
   StringTrimRight(sym);
   if(sym == "")
      sym = _Symbol;
   string dir = InpDirection;
   StringToUpper(dir);
   if(dir != "BUY" && dir != "SELL")
     {
      Print("[GWTEST] XATO: InpDirection faqat BUY yoki SELL bo'lishi mumkin");
      return false;
     }
   if(!SymbolSelect(sym, true))
     {
      PrintFormat("[GWTEST] XATO: '%s' simvoli topilmadi (Market Watch ga qo'shib bo'lmadi)", sym);
      return false;
     }
   s.sym       = sym;
   s.dir       = dir;
   s.digits    = (int)SymbolInfoInteger(sym, SYMBOL_DIGITS);
   s.point     = SymbolInfoDouble(sym, SYMBOL_POINT);
   s.spreadPts = (int)SymbolInfoInteger(sym, SYMBOL_SPREAD);

   MqlRates r[];
   ArraySetAsSeries(r, true);
   int got = -1;
   for(int attempt = 0; attempt < 10 && got < 16; attempt++)
     {
      got = CopyRates(sym, PERIOD_H1, 0, 20, r);
      if(got < 16)
         Sleep(300);
     }
   if(got < 16)
     {
      PrintFormat("[GWTEST] XATO: %s uchun H1 sham tarixi yetarli emas (%d ta). Grafikni oching va tarix yuklanishini kuting", sym, got);
      return false;
     }

   double sumTr = 0.0;
   for(int k = 1; k <= 14; k++)
      sumTr += MathMax(r[k].high - r[k].low,
                       MathMax(MathAbs(r[k].high - r[k + 1].close), MathAbs(r[k].low - r[k + 1].close)));
   s.atr = sumTr / 14.0;
   if(s.atr <= 0.0)
     {
      PrintFormat("[GWTEST] XATO: %s uchun ATR hisoblab bo'lmadi (narx harakati yo'q)", sym);
      return false;
     }

   double bid = SymbolInfoDouble(sym, SYMBOL_BID);
   double ask = SymbolInfoDouble(sym, SYMBOL_ASK);
   if(bid <= 0.0 || ask <= 0.0)
     {
      bid = r[1].close;
      ask = r[1].close;
     }
   double sign = (dir == "BUY") ? 1.0 : -1.0;
   s.entry = (dir == "BUY") ? ask : bid;
   s.sl    = s.entry - sign * 1.5 * s.atr;          // R = 1.5 ATR (robotdagi standart)
   s.tp1   = s.entry + sign * 1.5 * s.atr;          // 1R
   s.tp3   = s.entry + sign * 3.75 * s.atr;         // 2.5R

   double sumFast = 0.0;
   double sumSlow = 0.0;
   for(int k = 1; k <= 15; k++)
     {
      sumSlow += r[k].close;
      if(k <= 5)
         sumFast += r[k].close;
     }
   s.fast = sumFast / 5.0;                          // namuna: SMA(5)
   s.slow = sumSlow / 15.0;                         // namuna: SMA(15)
   s.rsi  = 45.0;                                   // namuna qiymat

   s.candles = "[";
   for(int k = 5; k >= 1; k--)
     {
      s.candles += StringFormat("{\"o\":%s,\"h\":%s,\"l\":%s,\"c\":%s}",
                                DoubleToString(r[k].open, s.digits),
                                DoubleToString(r[k].high, s.digits),
                                DoubleToString(r[k].low, s.digits),
                                DoubleToString(r[k].close, s.digits));
      if(k > 1)
         s.candles += ",";
     }
   s.candles += "]";
   return true;
  }

//+------------------------------------------------------------------+
//| So'rov tanalari (shablonlar robotdagi QueryAi / NotifyEvent bilan  |
//| bir xil maydonlarga ega; faqat timeframe "TEST-..." deb belgilanadi)|
//+------------------------------------------------------------------+
string BuildEvaluatePayload(const GwSample &s)
  {
   double spreadAtrPct = (s.atr > 0.0) ? s.spreadPts * s.point / s.atr * 100.0 : 0.0;
   string payload = StringFormat(
      "{\"symbol\":\"%s\",\"timeframe\":\"%s\",\"direction\":\"%s\","
      "\"entry_price\":%s,\"sl_price\":%s,\"tp1_price\":%s,\"tp3_price\":%s,"
      "\"ema_fast\":%s,\"ema_slow\":%s,\"rsi\":%.2f,\"atr\":%s,"
      "\"spread_points\":%d,\"point\":%s,\"spread_atr_pct\":%.1f,"
      "\"balance\":%.2f,\"equity\":%.2f,\"open_positions\":%d,"
      "\"recent_candles\":%s}",
      s.sym, TestTimeframe(), s.dir,
      DoubleToString(s.entry, s.digits), DoubleToString(s.sl, s.digits),
      DoubleToString(s.tp1, s.digits), DoubleToString(s.tp3, s.digits),
      DoubleToString(s.fast, s.digits), DoubleToString(s.slow, s.digits), s.rsi, DoubleToString(s.atr, s.digits),
      s.spreadPts, DoubleToString(s.point, 8), spreadAtrPct,
      AccountInfoDouble(ACCOUNT_BALANCE), AccountInfoDouble(ACCOUNT_EQUITY), PositionsTotal(),
      s.candles);
   return payload;
  }

string BuildEventPayload(const GwSample &s)
  {
   string payload = StringFormat(
      "{\"symbol\":\"%s\",\"timeframe\":\"%s\",\"event_type\":\"OPENED\",\"direction\":\"%s\","
      "\"ticket\":%I64u,\"entry_price\":%s,\"event_price\":%s,\"new_sl\":%s,"
      "\"closed_lots\":%.2f,\"remaining_lots\":%.2f,\"profit_usd\":%.2f,"
      "\"balance\":%.2f,\"equity\":%.2f,"
      "\"note\":\"GatewayTest.mq5 sinov xabari - haqiqiy bitim emas\"}",
      s.sym, TestTimeframe(), s.dir, (ulong)0,
      DoubleToString(s.entry, s.digits), DoubleToString(s.entry, s.digits), DoubleToString(s.sl, s.digits),
      0.0, 0.0, 0.0,
      AccountInfoDouble(ACCOUNT_BALANCE), AccountInfoDouble(ACCOUNT_EQUITY));
   return payload;
  }

//+------------------------------------------------------------------+
//| Qadamlar                                                          |
//+------------------------------------------------------------------+
// 1/4: gateway ishlayaptimi va MT5 unga ruxsat berganmi. false = keyingi qadamlarni o'tkazib yuboring
bool StepHealth(const string base)
  {
   int code, err;
   ulong ms;
   string resp;
   PrintFormat("[GWTEST] 1/4  GET %s/health", base);
   if(!Http("GET", base + "/health", "", code, err, resp, ms))
     {
      Report(false, "gateway javob bermadi");
      ExplainFailure(code, err, resp);
      return !IsConnectionFatal(code, err);
     }
   string status    = ExtractJsonString(resp, "status");
   string providers = ExtractJsonArray(resp, "active_ai_providers");
   Report(status == "online", StringFormat("gateway javob berdi: HTTP %d, %d ms, status=%s, versiya=%s",
                                           code, (int)ms, status, ExtractJsonString(resp, "version")));
   PrintFormat("[GWTEST]       AI provayderlar: %s | Telegram: %s | gateway byudjeti: %s s",
               (providers == "" ? "YO'Q" : providers), ExtractJsonString(resp, "telegram_enabled"),
               ExtractJsonString(resp, "budget_sec"));
   if(providers == "")
      Report(false, "faol AI provayder yo'q: .env da kamida bitta API kaliti bo'lishi kerak (robot signallari rad etiladi)");
   if(ExtractJsonString(resp, "telegram_enabled") != "true")
      Report(false, "Telegram o'chiq: .env da TELEGRAM_BOT_TOKEN va TELEGRAM_CHAT_ID bo'lishi kerak");
   return true;
  }

// 2/4: robot yuboradigan /evaluate so'rovi
void StepEvaluate(const string base, const GwSample &s)
  {
   int code, err;
   ulong ms;
   string resp;
   PrintFormat("[GWTEST] 2/4  POST %s/evaluate  (%s %s, TEST belgisi bilan; AI chaqiriladi)", base, s.sym, s.dir);
   string payload = BuildEvaluatePayload(s);
   if(!Http("POST", base + "/evaluate", payload, code, err, resp, ms))
     {
      Report(false, "/evaluate javob bermadi");
      ExplainFailure(code, err, resp);
      return;
     }
   string decision = ExtractJsonString(resp, "decision");
   StringToUpper(decision);
   string provider = ExtractJsonString(resp, "provider_used");
   PrintFormat("[GWTEST]       javob: %s", StringSubstr(resp, 0, 400));
   Report(decision == "APPROVE" || decision == "REJECT",
          StringFormat("/evaluate ishladi: qaror=%s, provayder=%s, %d ms (kutish chegarasi %d ms)",
                       decision, provider, (int)ms, InpTimeoutMs));
   if(provider == "none_fallback")
     {
      Report(false, "AI kalitlari yo'q: gateway .env da GROQ_API_KEY / GEMINI_API_KEY / OPENROUTER_API_KEY ni tekshiring");
     }
   else
      if(provider == "error_fallback")
        {
         Report(false, "barcha AI provayderlar xato berdi: gateway oynasidagi logni ko'ring");
        }
      else
         if(provider == "rules")
           {
            Print("[GWTEST]       eslatma: qoida (spred/SL) bo'yicha rad etildi; ulanish OK. Qaror ahamiyatsiz, muhimi javob kelgani");
           }
  }

// 3/4: bitim hodisasi
void StepEvent(const string base, const GwSample &s)
  {
   int code, err;
   ulong ms;
   string resp;
   PrintFormat("[GWTEST] 3/4  POST %s/trade-event  (OPENED, TEST belgisi bilan)", base);
   if(!Http("POST", base + "/trade-event", BuildEventPayload(s), code, err, resp, ms))
     {
      Report(false, "/trade-event javob bermadi");
      ExplainFailure(code, err, resp);
      return;
     }
   Report(ExtractJsonString(resp, "ok") == "true", StringFormat("/trade-event qabul qilindi: HTTP %d, %d ms", code, (int)ms));
  }

// 4/4: Telegram
void StepTelegram(const string base)
  {
   int code, err;
   ulong ms;
   string resp;
   PrintFormat("[GWTEST] 4/4  POST %s/test-telegram", base);
   if(!Http("POST", base + "/test-telegram", "{}", code, err, resp, ms))
     {
      Report(false, "/test-telegram javob bermadi");
      ExplainFailure(code, err, resp);
      return;
     }
   Report(ExtractJsonString(resp, "ok") == "true",
          StringFormat("Telegram xabari yuborildi (HTTP %d, %d ms). Telefoningizni tekshiring", code, (int)ms));
   if(ExtractJsonString(resp, "ok") != "true")
      Print("[GWTEST]       sabab: gateway Telegramga yubora olmadi. .env dagi TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID ni tekshiring");
  }

//+------------------------------------------------------------------+
//| Skript kirish nuqtasi                                             |
//+------------------------------------------------------------------+
void OnStart()
  {
   string base = InpBaseUrl;
   StringTrimLeft(base);
   StringTrimRight(base);
   while(StringLen(base) > 0 && StringGetCharacter(base, StringLen(base) - 1) == '/')
      base = StringSubstr(base, 0, StringLen(base) - 1);

   Print("[GWTEST] ===== Gateway ulanish sinovi v1.00 =====");
   PrintFormat("[GWTEST] Manzil: %s | kutish: %d ms | hisob: %s", base, InpTimeoutMs,
               (AccountInfoInteger(ACCOUNT_TRADE_MODE) == ACCOUNT_TRADE_MODE_REAL ? "REAL" : "demo/kontest"));
   if(!TerminalInfoInteger(TERMINAL_CONNECTED))
      Print("[GWTEST] ESLATMA: MT5 broker serveriga ulanmagan (narxlar eskirgan bo'lishi mumkin)");

   g_ok = 0;
   g_fail = 0;

   if(!StepHealth(base))
     {
      Print("[GWTEST] ===== NATIJA: XATO. Gateway ga yetib bo'lmadi, qolgan qadamlar bajarilmadi. Yuqoridagi 'sabab' ni o'qing =====");
      return;
     }

   if(InpSendEvaluate || InpSendEvent)
     {
      GwSample s;
      if(CollectSample(s))
        {
         if(InpSendEvaluate)
            StepEvaluate(base, s);
         if(InpSendEvent)
            StepEvent(base, s);
        }
      else
         Report(false, "namuna ma'lumotlarni to'plab bo'lmadi (yuqoridagi xatoga qarang)");
     }
   if(InpTestTelegram)
      StepTelegram(base);

   if(g_fail == 0)
      PrintFormat("[GWTEST] ===== NATIJA: HAMMASI OK (%d tekshiruv). MT5 -> gateway -> Telegram ulanishi ishlayapti =====", g_ok);
   else
      PrintFormat("[GWTEST] ===== NATIJA: %d ta XATO, %d ta OK. Yuqoridagi XATO qatorlarini o'qing =====", g_fail, g_ok);
  }
//+------------------------------------------------------------------+
