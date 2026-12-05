//+------------------------------------------------------------------+
//|                                   Gemini_SMC_Titan_V22_AI.mq5    |
//|   SOLUSD 24/7 Crypto + Multi-AI Gateway + Trade Events (v22.5)    |
//+------------------------------------------------------------------+
//| V22.5 tuzatishlari:                                               |
//|  1. Holat (TP darajalari, boshlang'ich SL, TP1/TP2 flaglari)      |
//|     GlobalVariable'larda saqlanadi. Restartdan keyin BUY 50% ni    |
//|     zararda yopish va darhol Timeout bilan yopish xatosi tuzatildi.|
//|  2. Timeout pozitsiya ochilish vaqtidan (iBarShift) hisoblanadi.  |
//|  3. SL boshqaruvi har tikda qayta urinadi, stop-level tekshiriladi.|
//|  4. Lot: min lot riski InpHardMaxRiskPct dan oshsa - savdo yo'q.   |
//|  5. AI javobidan keyin narx yangilanadi, siljish tekshiriladi.     |
//|  6. Filling rejimi broker bo'yicha avtomatik (FOK xatosi tuzatildi)|
//|  7. Spred filtri, kunlik zarar limiti, AutoTrading tekshiruvi.     |
//|  8. Pivot qidiruvi shakllanayotgan (0-) shamni ishlatmaydi.        |
//+------------------------------------------------------------------+
#property copyright "Gemini SMC Titan V22.5 AI [SOLUSD 24/7]"
#property version   "22.50"

#include <Trade\Trade.mqh>

//--- 1. Sun'iy Intellekt (AI Gateway) Sozlamalari
input group "=== 1. AI Risk Gateway ==="
input bool     InpUseAiGateway      = true;    // Jonli savdoda AI Gateway ishlatish
input string   InpAiGatewayUrl      = "http://127.0.0.1:8000/evaluate";    // Signal baholash URL
input string   InpAiEventUrl        = "http://127.0.0.1:8000/trade-event"; // TP1/TP2/BE/Yopilish URL
input bool     InpNotifyTradeEvents = true;    // Bitim hodisalarini Telegramga yuborish
input int      InpAiTimeoutMs       = 8000;    // AI javob kutish vaqti (ms)
input double   InpMaxPriceDriftAtr  = 0.30;    // AI kutish paytida narx siljishi chegarasi (ATR)
input bool     InpFallbackTrade     = false;   // AI server o'chiq bo'lsa savdo qilsinmi?

//--- 2. Trend va Yo'nalish Nazorati
input group "=== 2. Trend va Yo'nalish ==="
input bool     InpAllowLong      = true;    // LONG (Xarid) savdolariga ruxsat
input bool     InpAllowShort     = true;    // SHORT (Sotish) savdolariga ruxsat
input int      InpEmaSlow        = 200;     // Trend EMA Davri
input int      InpEmaFast        = 50;      // Tez EMA Davri
input int      InpAtrPeriod      = 14;      // ATR Davri
input double   InpAtrMult        = 0.50;    // SL Buferi (ATR ko'paytuvchi)

//--- 3. Risk va Lot Boshqaruvi
input group "=== 3. Risk va Lot Boshqaruvi ==="
input bool     InpUseFixedLot    = false;   // Qat'iy lot ishlatish
input double   InpFixedLot       = 0.02;    // Qat'iy lot hajmi
input double   InpRiskPercent    = 0.8;     // Bitta Savdo Xatari (%)
input double   InpMaxLot         = 5.00;    // Ruxsat etilgan maksimal lot
input double   InpHardMaxRiskPct = 5.0;     // Min lot bilan ruxsat etilgan MAKS risk (%)
input double   InpMaxDailyLossPct= 6.0;     // Kunlik maks zarar (%), 0 = o'chiq
input int      InpMaxSpreadPoints= 500;     // Maks spred (punkt), 0 = o'chiq
input double   InpMaxSpreadAtrFrac= 0.20;    // Maks spred = ATR ning shu ulushi (0 = o'chiq). Brokerning xonalariga bog'liq emas
input int      InpBeBufferPoints = 30;      // Break-Even buferi (punkt, spred/komissiya uchun)
input bool     InpUseTrail       = true;    // TP2 dan keyin Trailing Stop Yoqish
input double   InpTrailATR       = 1.5;     // Trailing Stop ATR
input int      InpMaxBars        = 160;     // Maks Savdo Davomiyligi (bar)

//--- 4. Fibonacci Kengaytmalari va Qisman Yopish
input group "=== 4. Fibonacci va Partial Close ==="
input double   InpFiboTp1        = 1.618;   // TP1 (50% yopish + SL 50% qisqaradi)
input double   InpFiboTp2        = 2.200;   // TP2 (25% yopish + To'liq Break-Even)
input double   InpFiboTp3        = 3.000;   // TP3 (Yakuniy TP darajasi)
input bool     InpPartialClose   = true;    // TP1 va TP2 da qisman yopishni yoqish

//--- 5. Vaqt va Hafta Kunlari Filtri
input group "=== 5. Sessiya va Kunlar Filtri ==="
input bool     InpUseTimeFilter  = false;   // Soat filtrini yoqish
input int      InpStartHour      = 0;       // Savdo boshlanish soati (server vaqti)
input int      InpEndHour        = 24;      // Savdo tugash soati (13:00 gacha)
input bool     InpTradeMon       = true;    // Dushanba savdo qilish
input bool     InpTradeTue       = true;    // Seshanba savdo qilish
input bool     InpTradeWed       = true;    // Chorshanba savdo qilish
input bool     InpTradeThu       = true;    // Payshanba savdo qilish
input bool     InpTradeFri       = true;    // Juma savdo qilish
input bool     InpTradeSat       = true;    // Shanba savdo qilish (Kripto 24/7)
input bool     InpTradeSun       = true;    // Yakshanba savdo qilish (Kripto 24/7)

//--- 6. SMC, Engulfing va Tizim
input group "=== 6. SMC va Tizim ==="
input int      InpSwingLen       = 8;       // Pivot Uzunligi
input int      InpPivotWindow    = 45;      // Pivot Oynasi (bar)
input double   InpEngulfMult     = 1.05;    // Min Engulf Kuch Filtri
input double   InpMaxEngulfMult  = 2.8;     // Max Engulf Sham Chegarasi (Spayk himoyasi)
input bool     InpUseBosFilter   = false;   // BOS/Break Konfluensiyasi
input bool     InpUseRsiFilter   = true;    // RSI Filtri
input int      InpRsiPeriod      = 14;      // RSI Davri
input int      InpRsiOB          = 72;      // RSI Ortiqcha Olingan
input int      InpRsiOS          = 28;      // RSI Ortiqcha Sotilgan
input double   InpRsiLongMax     = 68.0;    // LONG uchun RSI yuqori chegarasi
input double   InpRsiShortMin    = 32.0;    // SHORT uchun RSI pastki chegarasi
input ulong    InpMagicNumber    = 222333;  // Robotning noyob ID raqami
input int      InpSlippage       = 50;      // Maksimal sirpanish (punkt)

//--- 7. Vizual Yon Panel Sozlamalari (Ixcham Chap Panel)
input group "=== 7. Vizual Yon Panel ==="
input bool     InpShowPanel      = true;    // Chap yon panelni ko'rsatish
input int      InpPanelX         = 12;      // Chap chetdan masofa (piksel)
input int      InpPanelY         = 26;      // Yuqori chetdan masofa (piksel)

CTrade         trade;
int            hEmaSlow, hEmaFast, hAtr, hRsi;
datetime       lastBarTime    = 0;
int            signalBar      = 0;
double         takeProfit1    = 0.0;
double         takeProfit2    = 0.0;
double         takeProfit3    = 0.0;
double         fiboZoneZero   = 0.0;
double         fiboZoneOne    = 0.0;
double         lastEntry      = 0.0;
double         lastSL         = 0.0;
double         currentRR      = 0.0;
int            tp1Hit         = 0;
int            tp2Hit         = 0;
int            tp3Hit         = 0;
bool           isBuyPos       = false;
bool           isBEActive     = false;
bool           isTimeoutClose = false;

//--- Panel holat o'zgaruvchilari
string         uiSignalText  = "Kutilmoqda...";
color          uiSignalColor = clrSilver;
string         uiReasonText  = "--";
string         uiSignalTime  = "--";
string         uiAiStatus    = "Tayyor";
color          uiAiColor     = clrAqua;

string         uiPrefix      = "GST_SOL_";

//--- Pozitsiya holati (restartdan keyin GlobalVariable'dan tiklanadi)
ulong          stTicket      = 0;      // holat qaysi pozitsiyaga tegishli
bool           stValid       = false;  // TP darajalari ma'lummi
double         initialSL     = 0.0;    // boshlang'ich SL (SL 50% qisqarishi uchun)

int OnInit()
  {
   trade.SetExpertMagicNumber(InpMagicNumber);
   trade.SetDeviationInPoints(InpSlippage);
   trade.SetTypeFillingBySymbol(_Symbol);   // FOK hamma brokerda ishlamaydi (10030 xato)

   hEmaSlow = iMA(_Symbol, _Period, InpEmaSlow, 0, MODE_EMA, PRICE_CLOSE);
   hEmaFast = iMA(_Symbol, _Period, InpEmaFast, 0, MODE_EMA, PRICE_CLOSE);
   hAtr     = iATR(_Symbol, _Period, InpAtrPeriod);
   hRsi     = iRSI(_Symbol, _Period, InpRsiPeriod, PRICE_CLOSE);

   if(hEmaSlow == INVALID_HANDLE || hEmaFast == INVALID_HANDLE ||
      hAtr == INVALID_HANDLE || hRsi == INVALID_HANDLE)
      return(INIT_FAILED);

   if(InpShowPanel && !MQLInfoInteger(MQL_TESTER))
     {
      ObjectsDeleteAll(0, uiPrefix);
      BuildDashboard();
      UpdateDashboard();
     }

   return(INIT_SUCCEEDED);
  }

void OnDeinit(const int reason)
  {
   IndicatorRelease(hEmaSlow);
   IndicatorRelease(hEmaFast);
   IndicatorRelease(hAtr);
   IndicatorRelease(hRsi);
   ObjectsDeleteAll(0, uiPrefix);
   ChartRedraw(0);
  }

//+------------------------------------------------------------------+
//| Ixcham Chap Yon Panel Yaratish va Yangilash Funksiyalari         |
//+------------------------------------------------------------------+
void CreateRect(string name, int xDist, int yDist, int w, int h, color bgClr, color brdClr)
  {
   string fullName = uiPrefix + name;
   if(ObjectFind(0, fullName) < 0)
      ObjectCreate(0, fullName, OBJ_RECTANGLE_LABEL, 0, 0, 0);
   ObjectSetInteger(0, fullName, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(0, fullName, OBJPROP_XDISTANCE, xDist);
   ObjectSetInteger(0, fullName, OBJPROP_YDISTANCE, yDist);
   ObjectSetInteger(0, fullName, OBJPROP_XSIZE, w);
   ObjectSetInteger(0, fullName, OBJPROP_YSIZE, h);
   ObjectSetInteger(0, fullName, OBJPROP_BGCOLOR, bgClr);
   ObjectSetInteger(0, fullName, OBJPROP_BORDER_TYPE, BORDER_FLAT);
   ObjectSetInteger(0, fullName, OBJPROP_BORDER_COLOR, brdClr);
   ObjectSetInteger(0, fullName, OBJPROP_BACK, false);
   ObjectSetInteger(0, fullName, OBJPROP_SELECTABLE, false);
  }

void CreateText(string name, int xDist, int yDist, string text, color txtClr, int fontSize = 7, bool bold = false)
  {
   string fullName = uiPrefix + name;
   if(ObjectFind(0, fullName) < 0)
      ObjectCreate(0, fullName, OBJ_LABEL, 0, 0, 0);
   ObjectSetInteger(0, fullName, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(0, fullName, OBJPROP_ANCHOR, ANCHOR_LEFT_UPPER);
   ObjectSetInteger(0, fullName, OBJPROP_XDISTANCE, xDist);
   ObjectSetInteger(0, fullName, OBJPROP_YDISTANCE, yDist);
   ObjectSetString(0, fullName, OBJPROP_TEXT, text);
   ObjectSetString(0, fullName, OBJPROP_FONT, bold ? "Segoe UI Semibold" : "Segoe UI");
   ObjectSetInteger(0, fullName, OBJPROP_FONTSIZE, fontSize);
   ObjectSetInteger(0, fullName, OBJPROP_COLOR, txtClr);
   ObjectSetInteger(0, fullName, OBJPROP_SELECTABLE, false);
  }

void BuildDashboard()
  {
   int W    = 248;
   int X    = InpPanelX;
   int Y    = InpPanelY;
   int step = 13;

   CreateRect("BG_MAIN", X, Y, W, 372, C'18,24,38', C'124,77,255');
   CreateRect("HDR_TOP", X, Y, W, 20, C'74,20,140', C'124,77,255');
   CreateText("TITLE", X + 8, Y + 3, "GEMINI SMC V22.5 - " + _Symbol, clrWhite, 8, true);

   CreateRect("SEC_MKT", X + 4, Y + 23, W - 8, 15, C'49,27,146', C'49,27,146');
   CreateText("SEC_MKT_T", X + 8, Y + 23, "BOZOR VA VAQT (24/7)", C'209,196,233', 7, true);

   string mktLabels[] = {"Narx / Spread:", "Vaqt (UZB):", "Trend (EMA):", "O'zgaruvchanlik:", "Sessiya:"};
   for(int i = 0; i < 5; i++)
     {
      int ry = Y + 40 + i * step;
      CreateText("MKT_L_" + IntegerToString(i), X + 8, ry, mktLabels[i], C'176,190,197', 7);
      CreateText("MKT_V_" + IntegerToString(i), X + 108, ry, "--", clrWhite, 7, true);
     }

   CreateRect("SEC_SIG", X + 4, Y + 108, W - 8, 15, C'49,27,146', C'49,27,146');
   CreateText("SEC_SIG_T", X + 8, Y + 108, "SIGNAL VA FIBONACCI", C'209,196,233', 7, true);

   string sigLabels[] = {"Signal:", "AI Gateway:", "Fibo (0 - 1):", "Stop Loss:", "TP1 (50% yopish):", "TP2 (25% yopish):", "TP3 (Yakuniy):", "Dinamik R:R:"};
   for(int i = 0; i < 8; i++)
     {
      int ry = Y + 125 + i * step;
      CreateText("SIG_L_" + IntegerToString(i), X + 8, ry, sigLabels[i], C'176,190,197', 7);
      CreateText("SIG_V_" + IntegerToString(i), X + 108, ry, "--", clrWhite, 7, true);
     }

   CreateRect("SEC_TEC", X + 4, Y + 232, W - 8, 15, C'49,27,146', C'49,27,146');
   CreateText("SEC_TEC_T", X + 8, Y + 232, "TEXNIK TAHLIL", C'209,196,233', 7, true);

   string tecLabels[] = {"Sabab:", "RSI (14):", "ATR (14):"};
   for(int i = 0; i < 3; i++)
     {
      int ry = Y + 249 + i * step;
      CreateText("TEC_L_" + IntegerToString(i), X + 8, ry, tecLabels[i], C'176,190,197', 7);
      CreateText("TEC_V_" + IntegerToString(i), X + 108, ry, "--", clrWhite, 7, true);
     }

   CreateRect("SEC_STS", X + 4, Y + 291, W - 8, 15, C'49,27,146', C'49,27,146');
   CreateText("SEC_STS_T", X + 8, Y + 291, "HOLAT VA HISOB", C'209,196,233', 7, true);

   string stsLabels[] = {"Signal vaqti:", "Jonli P&L:", "Holat:", "Balans / Marja:"};
   for(int i = 0; i < 4; i++)
     {
      int ry = Y + 308 + i * step;
      CreateText("STS_L_" + IntegerToString(i), X + 8, ry, stsLabels[i], C'176,190,197', 7);
      CreateText("STS_V_" + IntegerToString(i), X + 108, ry, "--", clrWhite, 7, true);
     }

   string dirMode = (InpAllowLong && InpAllowShort) ? "LONG+SHORT" : (InpAllowLong ? "LONG Only" : "SHORT Only");
   CreateText("FOOTER", X + 8, Y + 358, _Symbol + " " + TimeframeToString(_Period) + " | " + dirMode + " | ID:" + IntegerToString(InpMagicNumber), C'255,214,10', 7, true);
  }

void UpdateDashboard()
  {
   if(!InpShowPanel || MQLInfoInteger(MQL_TESTER)) return;

   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   int spread = (int)SymbolInfoInteger(_Symbol, SYMBOL_SPREAD);

   double emaSlowBuf[], emaFastBuf[], atrBuf[], rsiBuf[];
   ArraySetAsSeries(emaSlowBuf, true);
   ArraySetAsSeries(emaFastBuf, true);
   ArraySetAsSeries(atrBuf, true);
   ArraySetAsSeries(rsiBuf, true);

   double e200 = (CopyBuffer(hEmaSlow, 0, 0, 1, emaSlowBuf) == 1) ? emaSlowBuf[0] : bid;
   double e50  = (CopyBuffer(hEmaFast, 0, 0, 1, emaFastBuf) == 1) ? emaFastBuf[0] : bid;
   double atrV = (CopyBuffer(hAtr,     0, 0, 1, atrBuf)     == 1) ? atrBuf[0]     : 0.0;
   double rsiV = (CopyBuffer(hRsi,     0, 0, 1, rsiBuf)     == 1) ? rsiBuf[0]     : 50.0;

   datetime uzTime = TimeGMT() + 5 * 3600;
   string uzStr = TimeToString(uzTime, TIME_MINUTES);

   bool dualBull = (bid > e200 && e50 > e200);
   bool dualBear = (bid < e200 && e50 < e200);
   string trendStr = dualBull ? "Kuchli O'sish" : (bid > e200 ? "O'sish" : (dualBear ? "Kuchli Tushish" : "Tushish"));
   color trendClr  = dualBull ? clrLime : (bid > e200 ? clrLawnGreen : (dualBear ? clrTomato : clrOrange));

   bool sessOK = IsTradingTimeAllowed();
   string sessStr = !InpUseTimeFilter ? (sessOK ? "24/7 Kripto Faol" : "Kun filtri: yopiq") : (sessOK ? StringFormat("Ruxsat (%02d-%02d)", InpStartHour, InpEndHour) : StringFormat("Yopiq (%02d-%02d)", InpStartHour, InpEndHour));
   color sessClr  = sessOK ? clrLime : clrTomato;

   ObjectSetString(0, uiPrefix + "MKT_V_0", OBJPROP_TEXT, DoubleToString(bid, _Digits) + " (" + IntegerToString(spread) + "pt)");
   ObjectSetString(0, uiPrefix + "MKT_V_1", OBJPROP_TEXT, uzStr + " (Toshkent)");
   ObjectSetString(0, uiPrefix + "MKT_V_2", OBJPROP_TEXT, trendStr);
   ObjectSetInteger(0, uiPrefix + "MKT_V_2", OBJPROP_COLOR, trendClr);
   ObjectSetString(0, uiPrefix + "MKT_V_3", OBJPROP_TEXT, atrV > 0 ? "Faol (ATR " + DoubleToString(atrV, _Digits) + ")" : "O'rtacha");
   ObjectSetInteger(0, uiPrefix + "MKT_V_3", OBJPROP_COLOR, clrAqua);
   ObjectSetString(0, uiPrefix + "MKT_V_4", OBJPROP_TEXT, sessStr);
   ObjectSetInteger(0, uiPrefix + "MKT_V_4", OBJPROP_COLOR, sessClr);

   ObjectSetString(0, uiPrefix + "SIG_V_0", OBJPROP_TEXT, uiSignalText);
   ObjectSetInteger(0, uiPrefix + "SIG_V_0", OBJPROP_COLOR, uiSignalColor);
   ObjectSetString(0, uiPrefix + "SIG_V_1", OBJPROP_TEXT, uiAiStatus);
   ObjectSetInteger(0, uiPrefix + "SIG_V_1", OBJPROP_COLOR, uiAiColor);

   string zoneStr = (fiboZoneZero > 0) ? DoubleToString(fiboZoneZero, _Digits) + "-" + DoubleToString(fiboZoneOne, _Digits) : "--";
   ObjectSetString(0, uiPrefix + "SIG_V_2", OBJPROP_TEXT, zoneStr);
   ObjectSetInteger(0, uiPrefix + "SIG_V_2", OBJPROP_COLOR, clrYellow);

   string slStr = (lastSL > 0) ? DoubleToString(lastSL, _Digits) + (isBEActive ? " [BE]" : "") : "--";
   ObjectSetString(0, uiPrefix + "SIG_V_3", OBJPROP_TEXT, slStr);
   ObjectSetInteger(0, uiPrefix + "SIG_V_3", OBJPROP_COLOR, isBEActive ? clrOrange : clrTomato);

   ObjectSetString(0, uiPrefix + "SIG_V_4", OBJPROP_TEXT, takeProfit1 > 0 ? DoubleToString(takeProfit1, _Digits) + (tp1Hit == 1 ? " [OK]" : "") : "--");
   ObjectSetInteger(0, uiPrefix + "SIG_V_4", OBJPROP_COLOR, clrLime);
   ObjectSetString(0, uiPrefix + "SIG_V_5", OBJPROP_TEXT, takeProfit2 > 0 ? DoubleToString(takeProfit2, _Digits) + (tp2Hit == 1 ? " [OK]" : "") : "--");
   ObjectSetInteger(0, uiPrefix + "SIG_V_5", OBJPROP_COLOR, clrLime);
   ObjectSetString(0, uiPrefix + "SIG_V_6", OBJPROP_TEXT, takeProfit3 > 0 ? DoubleToString(takeProfit3, _Digits) + (tp3Hit == 1 ? " [OK]" : "") : "--");
   ObjectSetInteger(0, uiPrefix + "SIG_V_6", OBJPROP_COLOR, clrLime);
   ObjectSetString(0, uiPrefix + "SIG_V_7", OBJPROP_TEXT, currentRR > 0 ? "1 : " + DoubleToString(currentRR, 1) : "--");
   ObjectSetInteger(0, uiPrefix + "SIG_V_7", OBJPROP_COLOR, clrAqua);

   ObjectSetString(0, uiPrefix + "TEC_V_0", OBJPROP_TEXT, uiReasonText);
   string rsiTxt = DoubleToString(rsiV, 1) + (rsiV > InpRsiOB ? " (Ortiq)" : (rsiV < InpRsiOS ? " (Kam)" : " (OK)"));
   ObjectSetString(0, uiPrefix + "TEC_V_1", OBJPROP_TEXT, rsiTxt);
   ObjectSetInteger(0, uiPrefix + "TEC_V_1", OBJPROP_COLOR, (rsiV > InpRsiOB || rsiV < InpRsiOS) ? clrOrange : clrLime);
   ObjectSetString(0, uiPrefix + "TEC_V_2", OBJPROP_TEXT, DoubleToString(atrV, _Digits));

   double openProfit = 0.0;
   int activeCnt = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong t = PositionGetTicket(i);
      if(t > 0 && PositionGetString(POSITION_SYMBOL) == _Symbol && (ulong)PositionGetInteger(POSITION_MAGIC) == InpMagicNumber)
        {
         openProfit += PositionGetDouble(POSITION_PROFIT);
         activeCnt++;
        }
     }

   ObjectSetString(0, uiPrefix + "STS_V_0", OBJPROP_TEXT, uiSignalTime);
   string pnlTxt = (activeCnt > 0) ? ((openProfit >= 0 ? "+" : "") + DoubleToString(openProfit, 2) + " USD") : "0.00 USD";
   ObjectSetString(0, uiPrefix + "STS_V_1", OBJPROP_TEXT, pnlTxt);
   ObjectSetInteger(0, uiPrefix + "STS_V_1", OBJPROP_COLOR, activeCnt > 0 ? (openProfit >= 0 ? clrLime : clrTomato) : clrSilver);

   string stStr = (activeCnt > 0) ? (isBuyPos ? "LONG Ochiq" : "SHORT Ochiq") + (isBEActive ? " [BE]" : "") : "Signal kutilmoqda";
   ObjectSetString(0, uiPrefix + "STS_V_2", OBJPROP_TEXT, stStr);
   ObjectSetInteger(0, uiPrefix + "STS_V_2", OBJPROP_COLOR, activeCnt > 0 ? clrLime : clrSilver);

   double bal = AccountInfoDouble(ACCOUNT_BALANCE);
   double mLvl = AccountInfoDouble(ACCOUNT_MARGIN_LEVEL);
   string accStr = "$" + DoubleToString(bal, 2) + (mLvl > 0 ? " (" + DoubleToString(mLvl, 0) + "%)" : "");
   ObjectSetString(0, uiPrefix + "STS_V_3", OBJPROP_TEXT, accStr);

   ChartRedraw(0);
  }

string TimeframeToString(ENUM_TIMEFRAMES tf)
  {
   switch(tf)
     {
      case PERIOD_M1:  return "M1";
      case PERIOD_M5:  return "M5";
      case PERIOD_M15: return "M15";
      case PERIOD_M30: return "M30";
      case PERIOD_H1:  return "H1";
      case PERIOD_H4:  return "H4";
      case PERIOD_D1:  return "D1";
      default:         return EnumToString(tf);
     }
  }

string EscapeJsonString(string text)
  {
   StringReplace(text, "\\", "\\\\");
   StringReplace(text, "\"", "\\\"");
   StringReplace(text, "\r", " ");
   StringReplace(text, "\n", " ");
   return text;
  }

string ExtractJsonString(const string json, const string key)
  {
   string pattern = "\"" + key + "\":";
   int pos = StringFind(json, pattern);
   if(pos < 0) return "";
   pos += StringLen(pattern);
   while(pos < StringLen(json) && (StringGetCharacter(json, pos) == ' ' || StringGetCharacter(json, pos) == '\"'))
      pos++;
   int endPos = pos;
   while(endPos < StringLen(json))
     {
      ushort ch = StringGetCharacter(json, endPos);
      if(ch == '\"' || ch == ',' || ch == '}') break;
      endPos++;
     }
   return StringSubstr(json, pos, endPos - pos);
  }

double ExtractJsonNumber(const string json, const string key, double defaultVal)
  {
   string valStr = ExtractJsonString(json, key);
   if(valStr == "") return defaultVal;
   return StringToDouble(valStr);
  }

//+------------------------------------------------------------------+
//| Bitim Hodisalarini (/trade-event) Gateway'ga Yuborish            |
//+------------------------------------------------------------------+
void NotifyGatewayTradeEvent(string eventType, string dir, ulong ticket, double entryPrice,
                             double eventPrice, double newSL, double closedLots,
                             double remLots, double profitUSD, string note)
  {
   if(MQLInfoInteger(MQL_TESTER) || !InpUseAiGateway || !InpNotifyTradeEvents)
      return;

   string safeNote = EscapeJsonString(note);
   string payload = StringFormat(
      "{\"symbol\":\"%s\",\"timeframe\":\"%s\",\"event_type\":\"%s\",\"direction\":\"%s\","
      "\"ticket\":%I64u,\"entry_price\":%.5f,\"event_price\":%.5f,\"new_sl\":%.5f,"
      "\"closed_lots\":%.2f,\"remaining_lots\":%.2f,\"profit_usd\":%.2f,"
      "\"balance\":%.2f,\"equity\":%.2f,\"note\":\"%s\"}",
      _Symbol, TimeframeToString(_Period), eventType, dir,
      ticket, entryPrice, eventPrice, newSL,
      closedLots, remLots, profitUSD,
      AccountInfoDouble(ACCOUNT_BALANCE), AccountInfoDouble(ACCOUNT_EQUITY), safeNote
   );

   char postData[];
   char resultData[];
   string resultHeaders;
   int len = StringToCharArray(payload, postData, 0, WHOLE_ARRAY, CP_UTF8);
   if(len > 0) ArrayResize(postData, len - 1);

   string headers = "Content-Type: application/json\r\n";
   ResetLastError();
   int resCode = WebRequest("POST", InpAiEventUrl, headers, 5000, postData, resultData, resultHeaders);

   if(resCode != 200)
     {
      PrintFormat("TradeEvent [%s] yuborish xatosi (HTTP %d, Err %d)", eventType, resCode, GetLastError());
     }
   else
     {
      PrintFormat("TradeEvent [%s] muvaffaqiyatli yuborildi -> %s (P&L: %.2f$)", eventType, dir, profitUSD);
     }
  }

bool QueryAiRiskGateway(string direction, double entry, double sl, double tp1, double tp3,
                        double emaFast, double emaSlow, double rsi, double atr,
                        double &approvedRiskPct)
  {
   approvedRiskPct = InpRiskPercent;

   if(MQLInfoInteger(MQL_TESTER) || !InpUseAiGateway)
     {
      uiAiStatus = "O'chiq (Texnik)";
      uiAiColor  = clrSilver;
      return true;
     }

   uiAiStatus = "Tekshirilmoqda...";
   uiAiColor  = clrYellow;
   UpdateDashboard();

   string candlesJson = "[";
   for(int k = 5; k >= 1; k--)
     {
      candlesJson += StringFormat("{\"o\":%.5f,\"h\":%.5f,\"l\":%.5f,\"c\":%.5f}",
                                  iOpen(_Symbol, _Period, k),
                                  iHigh(_Symbol, _Period, k),
                                  iLow(_Symbol, _Period, k),
                                  iClose(_Symbol, _Period, k));
      if(k > 1) candlesJson += ",";
     }
   candlesJson += "]";

   int spread = (int)SymbolInfoInteger(_Symbol, SYMBOL_SPREAD);
   double balance = AccountInfoDouble(ACCOUNT_BALANCE);
   double equity  = AccountInfoDouble(ACCOUNT_EQUITY);

   string payload = StringFormat(
      "{\"symbol\":\"%s\",\"timeframe\":\"%s\",\"direction\":\"%s\","
      "\"entry_price\":%.5f,\"sl_price\":%.5f,\"tp1_price\":%.5f,\"tp3_price\":%.5f,"
      "\"ema_fast\":%.5f,\"ema_slow\":%.5f,\"rsi\":%.2f,\"atr\":%.5f,"
      "\"spread_points\":%d,\"balance\":%.2f,\"equity\":%.2f,\"open_positions\":%d,"
      "\"recent_candles\":%s}",
      _Symbol, TimeframeToString(_Period), direction,
      entry, sl, tp1, tp3,
      emaFast, emaSlow, rsi, atr,
      spread, balance, equity, CountMyPositions(), candlesJson
   );

   char postData[];
   char resultData[];
   string resultHeaders;
   int len = StringToCharArray(payload, postData, 0, WHOLE_ARRAY, CP_UTF8);
   if(len > 0) ArrayResize(postData, len - 1);

   string headers = "Content-Type: application/json\r\n";
   ResetLastError();
   int resCode = WebRequest("POST", InpAiGatewayUrl, headers, InpAiTimeoutMs, postData, resultData, resultHeaders);

   if(resCode != 200)
     {
      uiAiStatus = "Xato (HTTP " + IntegerToString(resCode) + ")";
      uiAiColor  = clrTomato;
      UpdateDashboard();
      PrintFormat("AI Gateway ulanish xatosi (HTTP %d, Err %d). Fallback=%s",
                  resCode, GetLastError(), InpFallbackTrade ? "true" : "false");
      return InpFallbackTrade;
     }

   string responseJson = CharArrayToString(resultData, 0, WHOLE_ARRAY, CP_UTF8);
   string decision = ExtractJsonString(responseJson, "decision");
   StringTrimLeft(decision);
   StringTrimRight(decision);
   StringToUpper(decision);                      // "approve" / "Approve" ham qabul qilinadi
   double aiRisk   = ExtractJsonNumber(responseJson, "risk_percent", InpRiskPercent);
   string provider = ExtractJsonString(responseJson, "provider_used");
   string reason   = ExtractJsonString(responseJson, "reason");

   PrintFormat("AI GATEWAY [%s] -> Qaror: %s | Risk: %.2f%% | Sabab: %s",
               provider, decision, aiRisk, reason);

   if(decision == "APPROVE")
     {
      approvedRiskPct = MathMax(0.1, MathMin(2.0, aiRisk));
      uiAiStatus = "APPROVE (" + provider + ")";
      uiAiColor  = clrLime;
      UpdateDashboard();
      return true;
     }

   uiAiStatus = "REJECT (" + provider + ")";
   uiAiColor  = clrTomato;
   UpdateDashboard();
   return false;
  }

bool IsTradingTimeAllowed()
  {
   MqlDateTime dt;
   TimeToStruct(TimeCurrent(), dt);

   if(dt.day_of_week == 0 && !InpTradeSun) return(false);
   if(dt.day_of_week == 1 && !InpTradeMon) return(false);
   if(dt.day_of_week == 2 && !InpTradeTue) return(false);
   if(dt.day_of_week == 3 && !InpTradeWed) return(false);
   if(dt.day_of_week == 4 && !InpTradeThu) return(false);
   if(dt.day_of_week == 5 && !InpTradeFri) return(false);
   if(dt.day_of_week == 6 && !InpTradeSat) return(false);

   if(InpUseTimeFilter)
     {
      if(dt.hour < InpStartHour || dt.hour >= InpEndHour)
         return(false);
     }

   return(true);
  }

double CalcSafeLot(ENUM_ORDER_TYPE orderType, double openPrice, double slPrice, double dynamicRiskPct)
  {
   double minLot  = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double maxLot  = MathMin(InpMaxLot, SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX));
   double stepLot = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);

   if(InpUseFixedLot)
      return(NormalizeDouble(MathMax(minLot, MathMin(maxLot, InpFixedLot)), 2));

   double profitForOneLot = 0.0;
   if(!OrderCalcProfit(orderType, _Symbol, 1.0, openPrice, slPrice, profitForOneLot))
     {
      Print("[V22] OrderCalcProfit xatosi - risk noma'lum, savdo ochilmaydi");
      return(0.0);                               // avval: min lot bilan ko'r-ko'rona kirardi
     }

   double lossPerOneLot = MathAbs(profitForOneLot);
   if(lossPerOneLot <= 0.0)
      return(0.0);

   double balance   = AccountInfoDouble(ACCOUNT_BALANCE);
   double riskMoney = balance * (dynamicRiskPct / 100.0);
   double rawLot    = riskMoney / lossPerOneLot;

   double lot = MathFloor(rawLot / stepLot + 1e-9) * stepLot;
   if(lot < minLot)
     {
      // Kichik depozit: min lot riski qat'iy chegaradan oshsa - savdo yo'q
      double minLotRisk = minLot * lossPerOneLot;
      if(minLotRisk > balance * InpHardMaxRiskPct / 100.0)
        {
         PrintFormat("[V22] Savdo o'tkazildi: min lot riski %.2f$ (%.1f%%) > %.1f%%",
                     minLotRisk, minLotRisk / balance * 100.0, InpHardMaxRiskPct);
         return(0.0);
        }
      lot = minLot;
     }
   lot = MathMin(maxLot, lot);
   return(NormalizeDouble(lot, 2));
  }

bool GetLastPivots(double &lastPH, int &phBar, double &lastPL, int &plBar)
  {
   lastPH = 0.0; phBar = -1;
   lastPL = 0.0; plBar = -1;

   int barsToScan = MathMin(Bars(_Symbol, _Period) - 1, InpPivotWindow + InpSwingLen * 2 + 5);
   // i - k >= 1 bo'lishi uchun InpSwingLen+1 dan boshlaymiz: 0-sham hali shakllanmoqda (repaint)
   for(int i = InpSwingLen + 1; i < barsToScan; i++)
     {
      if(lastPH == 0.0)
        {
         bool isPH = true;
         double cH = iHigh(_Symbol, _Period, i);
         for(int k = 1; k <= InpSwingLen; k++)
            if(iHigh(_Symbol, _Period, i - k) >= cH || iHigh(_Symbol, _Period, i + k) > cH)
              { isPH = false; break; }
         if(isPH) { lastPH = cH; phBar = i; }
        }

      if(lastPL == 0.0)
        {
         bool isPL = true;
         double cL = iLow(_Symbol, _Period, i);
         for(int k = 1; k <= InpSwingLen; k++)
            if(iLow(_Symbol, _Period, i - k) <= cL || iLow(_Symbol, _Period, i + k) < cL)
              { isPL = false; break; }
         if(isPL) { lastPL = cL; plBar = i; }
        }

      if(lastPH > 0.0 && lastPL > 0.0) break;
     }
   return(true);
  }

int CountMyPositions()
  {
   int cnt = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong ticket = PositionGetTicket(i);
      if(ticket > 0 && PositionGetString(POSITION_SYMBOL) == _Symbol &&
         (ulong)PositionGetInteger(POSITION_MAGIC) == InpMagicNumber)
         cnt++;
     }
   return(cnt);
  }

ulong GetActivePositionTicket()
  {
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong ticket = PositionGetTicket(i);
      if(ticket > 0 && PositionGetString(POSITION_SYMBOL) == _Symbol &&
         (ulong)PositionGetInteger(POSITION_MAGIC) == InpMagicNumber)
         return(ticket);
     }
   return(0);
  }

double ClosePartialVolume(ulong ticket, double currentVol, double closeRatio, double &realizedProfit)
  {
   realizedProfit = 0.0;
   if(!InpPartialClose) return(0.0);

   double minLot  = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double stepLot = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);

   if(currentVol <= minLot) return(0.0);

   double volToClose = MathFloor((currentVol * closeRatio) / stepLot) * stepLot;
   volToClose = NormalizeDouble(volToClose, 2);

   if(volToClose >= minLot && (currentVol - volToClose) >= minLot)
     {
      if(trade.PositionClosePartial(ticket, volToClose))
        {
         ulong dealTicket = trade.ResultDeal();
         if(dealTicket > 0 && HistoryDealSelect(dealTicket))
           {
            realizedProfit = HistoryDealGetDouble(dealTicket, DEAL_PROFIT)
                           + HistoryDealGetDouble(dealTicket, DEAL_SWAP)
                           + HistoryDealGetDouble(dealTicket, DEAL_COMMISSION);
           }
         return(volToClose);
        }
     }
   return(0.0);
  }

//+------------------------------------------------------------------+
//| Pozitsiya holatini saqlash / tiklash (GlobalVariable)            |
//| EA, terminal yoki TF qayta ishga tushsa ham holat yo'qolmaydi.    |
//+------------------------------------------------------------------+
string StKey(const ulong ticket, const string field)
  {
   return uiPrefix + IntegerToString((long)ticket) + "_" + field;
  }

void SaveState(const ulong ticket)
  {
   if(ticket == 0) return;
   GlobalVariableSet(StKey(ticket, "tp1"), takeProfit1);
   GlobalVariableSet(StKey(ticket, "tp2"), takeProfit2);
   GlobalVariableSet(StKey(ticket, "tp3"), takeProfit3);
   GlobalVariableSet(StKey(ticket, "sl0"), initialSL);
   GlobalVariableSet(StKey(ticket, "h1"),  tp1Hit);
   GlobalVariableSet(StKey(ticket, "h2"),  tp2Hit);
  }

bool LoadState(const ulong ticket)
  {
   stTicket = ticket;
   stValid  = false;
   if(!GlobalVariableCheck(StKey(ticket, "tp1")) || !GlobalVariableCheck(StKey(ticket, "sl0")))
      return false;
   takeProfit1 = GlobalVariableGet(StKey(ticket, "tp1"));
   takeProfit2 = GlobalVariableGet(StKey(ticket, "tp2"));
   takeProfit3 = GlobalVariableGet(StKey(ticket, "tp3"));
   initialSL   = GlobalVariableGet(StKey(ticket, "sl0"));
   tp1Hit      = (int)GlobalVariableGet(StKey(ticket, "h1"));
   tp2Hit      = (int)GlobalVariableGet(StKey(ticket, "h2"));
   isBEActive  = (tp2Hit == 1);
   stValid     = (takeProfit1 > 0.0 && takeProfit2 > 0.0 && initialSL > 0.0);
   return stValid;
  }

void DeleteState(const ulong ticket)
  {
   GlobalVariablesDeleteAll(uiPrefix + IntegerToString((long)ticket) + "_");
  }

// SL faqat foyda tomonga suriladi
bool IsBetterSL(const bool isBuy, const double candidate, const double current)
  {
   if(candidate <= 0.0) return false;
   if(current <= 0.0)   return true;
   return isBuy ? (candidate > current) : (candidate < current);
  }

//+------------------------------------------------------------------+
//| Kunlik zarar limiti (faqat shu EA: Symbol + Magic)               |
//+------------------------------------------------------------------+
bool DailyLossHit()
  {
   if(InpMaxDailyLossPct <= 0.0) return false;
   MqlDateTime dt;
   TimeToStruct(TimeCurrent(), dt);
   dt.hour = 0; dt.min = 0; dt.sec = 0;
   if(!HistorySelect(StructToTime(dt), TimeCurrent() + 60)) return false;

   double closed = 0.0;
   for(int i = HistoryDealsTotal() - 1; i >= 0; i--)
     {
      ulong t = HistoryDealGetTicket(i);
      if(t == 0 || HistoryDealGetString(t, DEAL_SYMBOL) != _Symbol ||
         (ulong)HistoryDealGetInteger(t, DEAL_MAGIC) != InpMagicNumber) continue;
      closed += HistoryDealGetDouble(t, DEAL_PROFIT) + HistoryDealGetDouble(t, DEAL_SWAP) +
                HistoryDealGetDouble(t, DEAL_COMMISSION);
     }
   double startBal = AccountInfoDouble(ACCOUNT_BALANCE) - closed;
   return (startBal > 0.0 && closed <= -startBal * InpMaxDailyLossPct / 100.0);
  }

//+------------------------------------------------------------------+
//| Ochiq pozitsiyani boshqarish: TP1/TP2 qisman yopish, SL, Timeout |
//+------------------------------------------------------------------+
void ManageOpenPositions()
  {
   if(CountMyPositions() == 0)
     {
      if(stTicket != 0) { DeleteState(stTicket); stTicket = 0; }
      stValid = false;
      tp1Hit = 0; tp2Hit = 0; tp3Hit = 0;
      isBEActive = false;
      return;
     }

   double atrBuf[];
   ArraySetAsSeries(atrBuf, true);
   double curAtr  = (CopyBuffer(hAtr, 0, 1, 1, atrBuf) == 1) ? atrBuf[0] : 0.0;   // yopilgan sham ATR
   double point   = SymbolInfoDouble(_Symbol, SYMBOL_POINT);
   double minDist = (double)MathMax(SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL),
                                    SymbolInfoInteger(_Symbol, SYMBOL_TRADE_FREEZE_LEVEL)) * point;

   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0 || PositionGetString(POSITION_SYMBOL) != _Symbol ||
         (ulong)PositionGetInteger(POSITION_MAGIC) != InpMagicNumber) continue;

      bool     isBuy = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY);
      double   beBuf = (double)MathMax(InpBeBufferPoints, 2 * (int)SymbolInfoInteger(_Symbol, SYMBOL_SPREAD)) * point;
      double   pOpen = PositionGetDouble(POSITION_PRICE_OPEN);
      double   pSL   = PositionGetDouble(POSITION_SL);
      double   pTP   = PositionGetDouble(POSITION_TP);
      double   pVol  = PositionGetDouble(POSITION_VOLUME);
      datetime pTime = (datetime)PositionGetInteger(POSITION_TIME);

      if(ticket != stTicket)
        {
         if(!LoadState(ticket))
            PrintFormat("[V22] #%I64u holati topilmadi - faqat SL/TP3/Timeout ishlaydi", ticket);
         isBuyPos  = isBuy;
         lastEntry = pOpen;
         lastSL    = pSL;
        }

      //--- Timeout: ochilish vaqtidan beri barlar (restart va Bars limitidan mustaqil)
      int barsElapsed = iBarShift(_Symbol, _Period, pTime, false);
      if(barsElapsed > InpMaxBars)
        {
         isTimeoutClose = true;
         if(!trade.PositionClose(ticket))
            PrintFormat("[V22] #%I64u Timeout yopish xatosi kod=%u", ticket, trade.ResultRetcode());
         continue;
        }

      if(!stValid)
         continue;   // TP darajalari noma'lum - qisman yopishni tavakkal qilmaymiz

      double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
      double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
      double cur = isBuy ? bid : ask;
      string dir = isBuy ? "BUY" : "SELL";

      //--- TP1: 50% yopish
      if(tp1Hit == 0 && (isBuy ? bid >= takeProfit1 : ask <= takeProfit1))
        {
         tp1Hit = 1;
         SaveState(ticket);
         double pr1 = 0.0;
         double cv1 = ClosePartialVolume(ticket, pVol, 0.50, pr1);
         double rv1 = PositionSelectByTicket(ticket) ? PositionGetDouble(POSITION_VOLUME) : pVol;
         double sl1 = isBuy ? pOpen - (pOpen - initialSL) * 0.50 : pOpen + (initialSL - pOpen) * 0.50;
         sl1 = IsBetterSL(isBuy, sl1, pSL) ? NormalizeDouble(sl1, _Digits) : pSL;   // Telegram'ga YANGI SL ketadi
         NotifyGatewayTradeEvent("TP1_PARTIAL", dir, ticket, pOpen, cur, sl1, cv1, rv1, pr1,
                                 cv1 > 0.0 ? "50% foyda olindi, SL 50% qisqaradi"
                                           : "TP1 yetildi (min lot saqlandi), SL 50% qisqaradi");
         pVol = rv1;
        }

      //--- TP2: qolganining 50% (25%) yopish + Break-Even
      if(tp2Hit == 0 && (isBuy ? bid >= takeProfit2 : ask <= takeProfit2))
        {
         tp2Hit = 1;
         SaveState(ticket);
         double pr2 = 0.0;
         double cv2 = ClosePartialVolume(ticket, pVol, 0.50, pr2);
         double rv2 = PositionSelectByTicket(ticket) ? PositionGetDouble(POSITION_VOLUME) : pVol;
         double sl2 = NormalizeDouble(isBuy ? pOpen + beBuf
                                            : pOpen - beBuf, _Digits);
         NotifyGatewayTradeEvent("TP2_PARTIAL", dir, ticket, pOpen, cur, sl2, cv2, rv2, pr2,
                                 cv2 > 0.0 ? "25% foyda olindi + SL Break-Even ga o'tadi"
                                           : "TP2 yetildi + SL Break-Even ga o'tadi");
        }

      //--- Maqsad SL holatdan har tikda qayta hisoblanadi.
      //    Modify rad etilsa (stop-level, requote) keyingi tikda yana urinadi.
      double target = pSL;
      if(tp1Hit == 1)
        {
         double halfSL = isBuy ? pOpen - (pOpen - initialSL) * 0.50
                               : pOpen + (initialSL - pOpen) * 0.50;
         if(IsBetterSL(isBuy, halfSL, target)) target = halfSL;
        }
      if(tp2Hit == 1)
        {
         isBEActive = true;
         double beSL = isBuy ? pOpen + beBuf : pOpen - beBuf;
         if(IsBetterSL(isBuy, beSL, target)) target = beSL;
         if(InpUseTrail && curAtr > 0.0)
           {
            double tr = isBuy ? bid - curAtr * InpTrailATR : ask + curAtr * InpTrailATR;
            if(IsBetterSL(isBuy, tr, target)) target = tr;
           }
        }
      target = NormalizeDouble(target, _Digits);

      if(!IsBetterSL(isBuy, target, pSL))
         continue;
      if(pSL > 0.0 && MathAbs(target - pSL) < point * 5)
         continue;                                   // mayda siljish - serverni band qilmaymiz
      if(isBuy ? (target > bid - minDist) : (target < ask + minDist))
         continue;                                   // stop-level: keyingi tikda

      if(trade.PositionModify(ticket, target, pTP))
        {
         lastSL = target;
         PrintFormat("[V22] #%I64u SL %s -> %s", ticket,
                     DoubleToString(pSL, _Digits), DoubleToString(target, _Digits));
        }
      else
         PrintFormat("[V22] #%I64u SL o'zgarmadi kod=%u %s", ticket,
                     trade.ResultRetcode(), trade.ResultRetcodeDescription());
     }
  }

//+------------------------------------------------------------------+
//| Bitim To'liq Yopilganda (TP3 / SL / BE) Telegram Xabari Yuborish |
//+------------------------------------------------------------------+
void OnTradeTransaction(const MqlTradeTransaction &trans,
                        const MqlTradeRequest &request,
                        const MqlTradeResult &result)
  {
   if(MQLInfoInteger(MQL_TESTER) || !InpUseAiGateway || !InpNotifyTradeEvents)
      return;

   if(trans.type != TRADE_TRANSACTION_DEAL_ADD || trans.deal == 0)
      return;

   if(!HistoryDealSelect(trans.deal))
      return;

   string dealSym  = HistoryDealGetString(trans.deal, DEAL_SYMBOL);
   ulong dealMagic = (ulong)HistoryDealGetInteger(trans.deal, DEAL_MAGIC);
   long dealEntry  = HistoryDealGetInteger(trans.deal, DEAL_ENTRY);

   if(dealSym != _Symbol || dealMagic != InpMagicNumber)
      return;

   if(dealEntry != DEAL_ENTRY_OUT && dealEntry != DEAL_ENTRY_OUT_BY)
      return;

   ulong posId = (ulong)HistoryDealGetInteger(trans.deal, DEAL_POSITION_ID);
   // Agar pozitsiya hali ochiq bo'lsa (TP1/TP2 qisman yopilish bo'lsa), bu yerda qayta yubormaymiz
   if(posId > 0 && PositionSelectByTicket(posId))
      return;

   long dealType  = HistoryDealGetInteger(trans.deal, DEAL_TYPE);
   string origDir = (dealType == DEAL_TYPE_BUY) ? "SELL" : "BUY";

   double closePrice = HistoryDealGetDouble(trans.deal, DEAL_PRICE);
   double closedVol  = HistoryDealGetDouble(trans.deal, DEAL_VOLUME);
   double netProfit  = HistoryDealGetDouble(trans.deal, DEAL_PROFIT)
                     + HistoryDealGetDouble(trans.deal, DEAL_SWAP)
                     + HistoryDealGetDouble(trans.deal, DEAL_COMMISSION);

   long dealReason = HistoryDealGetInteger(trans.deal, DEAL_REASON);
   string evType   = "CLOSED";
   string note     = "Bitim yakunlandi";

   if(dealReason == DEAL_REASON_TP)
     {
      evType = "TP3_CLOSED";
      note   = "TP3 yakuniy maqsadga yetdi!";
     }
   else if(dealReason == DEAL_REASON_SL)
     {
      if(isBEActive || tp2Hit == 1 || netProfit >= 0.0)
        {
         evType = "CLOSED";
         note   = "Break-Even / Trailing Stop himoyasida yopildi";
        }
      else
        {
         evType = "SL_HIT";
         note   = "Stop Loss darajasida yopildi";
        }
     }
   else if(isTimeoutClose)
     {
      evType = "CLOSED";
      note   = "Maksimal vaqt (MaxBars) tugagani sababli yopildi";
     }

   // Kirish narxi va butun pozitsiya natijasi (TP1/TP2 qismlari bilan) tarixdan olinadi -
   // EA qayta ishga tushgan bo'lsa ham to'g'ri bo'ladi
   double entryPx  = lastEntry;
   double totalPnL = 0.0;
   if(posId > 0 && HistorySelectByPosition(posId))
     {
      for(int j = 0; j < HistoryDealsTotal(); j++)
        {
         ulong d = HistoryDealGetTicket(j);
         if(d == 0) continue;
         if(HistoryDealGetInteger(d, DEAL_ENTRY) == DEAL_ENTRY_IN)
            entryPx = HistoryDealGetDouble(d, DEAL_PRICE);
         totalPnL += HistoryDealGetDouble(d, DEAL_PROFIT) + HistoryDealGetDouble(d, DEAL_SWAP) +
                     HistoryDealGetDouble(d, DEAL_COMMISSION);
        }
      note += StringFormat(" | Jami natija: %.2f$", totalPnL);
     }

   NotifyGatewayTradeEvent(evType, origDir, posId, entryPx, closePrice, lastSL,
                           closedVol, 0.0, netProfit, note);
   isTimeoutClose = false;
   if(posId > 0) DeleteState(posId);
  }

void OnTick()
  {
   ManageOpenPositions();
   UpdateDashboard();

   datetime curBarTime = iTime(_Symbol, _Period, 0);
   if(curBarTime == lastBarTime) return;
   lastBarTime = curBarTime;

   if(CountMyPositions() > 0) return;
   if(!IsTradingTimeAllowed()) return;
   if(!TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) || !MQLInfoInteger(MQL_TRADE_ALLOWED))
     {
      uiSignalText = "AutoTrading o'chiq"; uiSignalColor = clrOrange;
      return;
     }
   if(InpMaxSpreadPoints > 0 && SymbolInfoInteger(_Symbol, SYMBOL_SPREAD) > InpMaxSpreadPoints)
     {
      uiSignalText = "Spred juda katta"; uiSignalColor = clrOrange;
      return;
     }
   {
      // Spred ATR ga nisbatan: kriptoda (ayniqsa dam olish kunlari) spred keskin kengayadi
      double atrChk[];
      if(InpMaxSpreadAtrFrac > 0.0 && CopyBuffer(hAtr, 0, 1, 1, atrChk) == 1 && atrChk[0] > 0.0)
        {
         double spreadPrice = (double)SymbolInfoInteger(_Symbol, SYMBOL_SPREAD) * _Point;
         if(spreadPrice > atrChk[0] * InpMaxSpreadAtrFrac)
           {
            uiSignalText = "Spred > ATR*" + DoubleToString(InpMaxSpreadAtrFrac, 2); uiSignalColor = clrOrange;
            return;
           }
        }
   }
   if(DailyLossHit())
     {
      uiSignalText = StringFormat("Kunlik limit (%.1f%%)", InpMaxDailyLossPct); uiSignalColor = clrTomato;
      return;
     }

   double emaSlowBuf[], emaFastBuf[], atrBuf[], rsiBuf[];
   ArraySetAsSeries(emaSlowBuf, true);
   ArraySetAsSeries(emaFastBuf, true);
   ArraySetAsSeries(atrBuf, true);
   ArraySetAsSeries(rsiBuf, true);

   if(CopyBuffer(hEmaSlow, 0, 1, 3, emaSlowBuf) < 3 ||
      CopyBuffer(hEmaFast, 0, 1, 2, emaFastBuf) < 2 ||
      CopyBuffer(hAtr,     0, 1, 2, atrBuf)     < 2 ||
      CopyBuffer(hRsi,     0, 1, 2, rsiBuf)     < 2) return;

   double o1 = iOpen(_Symbol, _Period, 1), c1 = iClose(_Symbol, _Period, 1);
   double h1 = iHigh(_Symbol, _Period, 1), l1 = iLow(_Symbol, _Period, 1);
   double o2 = iOpen(_Symbol, _Period, 2), c2 = iClose(_Symbol, _Period, 2);
   double h2 = iHigh(_Symbol, _Period, 2), l2 = iLow(_Symbol, _Period, 2);

   double atr1 = atrBuf[0], rsi1 = rsiBuf[0];

   double sumRange = 0.0;
   for(int k = 1; k <= 20; k++)
      sumRange += (iHigh(_Symbol, _Period, k) - iLow(_Symbol, _Period, k));
   double avgRange  = sumRange / 20.0;
   double c1Range   = h1 - l1;
   bool validCandle = (c1Range > avgRange * InpEngulfMult) && (c1Range <= avgRange * InpMaxEngulfMult);

   double lastPH = 0.0, lastPL = 0.0;
   int phBar = -1, plBar = -1;
   GetLastPivots(lastPH, phBar, lastPL, plBar);

   bool recentPL = (plBar > 0 && plBar < InpPivotWindow);
   bool recentPH = (phBar > 0 && phBar < InpPivotWindow);

   bool dualBull = (c1 > emaSlowBuf[0]) && (emaFastBuf[0] > emaSlowBuf[0]) && (emaSlowBuf[0] > emaSlowBuf[2]);
   bool dualBear = (c1 < emaSlowBuf[0]) && (emaFastBuf[0] < emaSlowBuf[0]) && (emaSlowBuf[0] < emaSlowBuf[2]);

   bool rsiLongOK  = !InpUseRsiFilter || (rsi1 > InpRsiOS && rsi1 < InpRsiLongMax);
   bool rsiShortOK = !InpUseRsiFilter || (rsi1 > InpRsiShortMin && rsi1 < InpRsiOB);

   bool bullEngulf = InpAllowLong  && (c2 < o2) && (c1 > o1) && (c1 > h2) && validCandle && dualBull && recentPL && rsiLongOK;
   bool bearEngulf = InpAllowShort && (c2 > o2) && (c1 < o1) && (c1 < l2) && validCandle && dualBear && recentPH && rsiShortOK;

   bool bullStructOK = !InpUseBosFilter || (lastPH > 0.0 && c1 > lastPH);
   bool bearStructOK = !InpUseBosFilter || (lastPL > 0.0 && c1 < lastPL);

   if(bullEngulf && bullStructOK)
     {
      double fiboZero  = MathMin(l1, l2);
      double fiboOne   = MathMax(h1, h2);
      double fiboRange = fiboOne - fiboZero;
      if(fiboRange <= 0.0) return;

      double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
      double sl  = NormalizeDouble(fiboZero - atr1 * InpAtrMult, _Digits);
      double tp1 = NormalizeDouble(fiboZero + fiboRange * InpFiboTp1, _Digits);
      double tp2 = NormalizeDouble(fiboZero + fiboRange * InpFiboTp2, _Digits);
      double tp3 = NormalizeDouble(fiboZero + fiboRange * InpFiboTp3, _Digits);

      fiboZoneZero = fiboZero; fiboZoneOne = fiboOne;
      lastSL = sl; takeProfit1 = tp1; takeProfit2 = tp2; takeProfit3 = tp3;
      currentRR = (tp3 - ask) / MathMax(ask - sl, _Point);
      uiSignalText = "XARID (SOL Engulf)"; uiSignalColor = clrLime;
      uiReasonText = "EMA+Pivot+RSI";
      uiSignalTime = TimeToString(TimeGMT() + 5 * 3600, TIME_DATE | TIME_MINUTES);
      UpdateDashboard();

      double dynamicRisk = InpRiskPercent;
      if(!QueryAiRiskGateway("BUY", ask, sl, tp1, tp3, emaFastBuf[0], emaSlowBuf[0], rsi1, atr1, dynamicRisk))
         return;

      // AI javobi 8 soniyagacha kutilishi mumkin - narxni yangilab, siljishni tekshiramiz
      double askNow = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
      if(MathAbs(askNow - ask) > atr1 * InpMaxPriceDriftAtr)
        {
         PrintFormat("[V22] BUY bekor: AI kutish paytida narx %.2f ga siljidi", askNow - ask);
         uiSignalText = "Bekor: narx siljidi"; uiSignalColor = clrOrange;
         return;
        }
      ask = askNow;
      currentRR = (tp3 - ask) / MathMax(ask - sl, _Point);

      double lot = CalcSafeLot(ORDER_TYPE_BUY, ask, sl, dynamicRisk);
      if(lot <= 0.0) { uiSignalText = "O'tkazildi: risk katta"; uiSignalColor = clrOrange; }
      if(lot > 0.0 && sl < ask && tp3 > ask)
        {
         if(trade.Buy(lot, _Symbol, ask, sl, tp3, "Gemini V22.5 SOL Long"))
           {
            signalBar = (int)Bars(_Symbol, _Period) - 1;
            double execPrice = (trade.ResultPrice() > 0.0) ? trade.ResultPrice() : ask;
            lastEntry = execPrice; isBuyPos = true; isBEActive = false; isTimeoutClose = false;
            tp1Hit = 0; tp2Hit = 0; tp3Hit = 0;
            UpdateDashboard();

            ulong posTicket = GetActivePositionTicket();
            initialSL = sl;                       // holatni saqlash: restartdan keyin tiklanadi
            stTicket  = posTicket;
            stValid   = true;
            SaveState(posTicket);
            NotifyGatewayTradeEvent("OPENED", "BUY", posTicket, execPrice, execPrice, sl,
                                    0.0, lot, 0.0,
                                    "AI ruxsati bilan ochildi (Risk: " + DoubleToString(dynamicRisk, 2) + "%)");
           }
        }
     }
   else if(bearEngulf && bearStructOK)
     {
      double fiboZero  = MathMax(h1, h2);
      double fiboOne   = MathMin(l1, l2);
      double fiboRange = fiboZero - fiboOne;
      if(fiboRange <= 0.0) return;

      double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
      double sl  = NormalizeDouble(fiboZero + atr1 * InpAtrMult, _Digits);
      double tp1 = NormalizeDouble(fiboZero - fiboRange * InpFiboTp1, _Digits);
      double tp2 = NormalizeDouble(fiboZero - fiboRange * InpFiboTp2, _Digits);
      double tp3 = NormalizeDouble(fiboZero - fiboRange * InpFiboTp3, _Digits);

      fiboZoneZero = fiboZero; fiboZoneOne = fiboOne;
      lastSL = sl; takeProfit1 = tp1; takeProfit2 = tp2; takeProfit3 = tp3;
      currentRR = (bid - tp3) / MathMax(sl - bid, _Point);
      uiSignalText = "SOTISH (SOL Engulf)"; uiSignalColor = clrTomato;
      uiReasonText = "EMA+Pivot+RSI";
      uiSignalTime = TimeToString(TimeGMT() + 5 * 3600, TIME_DATE | TIME_MINUTES);
      UpdateDashboard();

      double dynamicRisk = InpRiskPercent;
      if(!QueryAiRiskGateway("SELL", bid, sl, tp1, tp3, emaFastBuf[0], emaSlowBuf[0], rsi1, atr1, dynamicRisk))
         return;

      // AI javobi 8 soniyagacha kutilishi mumkin - narxni yangilab, siljishni tekshiramiz
      double bidNow = SymbolInfoDouble(_Symbol, SYMBOL_BID);
      if(MathAbs(bidNow - bid) > atr1 * InpMaxPriceDriftAtr)
        {
         PrintFormat("[V22] SELL bekor: AI kutish paytida narx %.2f ga siljidi", bidNow - bid);
         uiSignalText = "Bekor: narx siljidi"; uiSignalColor = clrOrange;
         return;
        }
      bid = bidNow;
      currentRR = (bid - tp3) / MathMax(sl - bid, _Point);

      double lot = CalcSafeLot(ORDER_TYPE_SELL, bid, sl, dynamicRisk);
      if(lot <= 0.0) { uiSignalText = "O'tkazildi: risk katta"; uiSignalColor = clrOrange; }
      if(lot > 0.0 && sl > bid && tp3 < bid)
        {
         if(trade.Sell(lot, _Symbol, bid, sl, tp3, "Gemini V22.5 SOL Short"))
           {
            signalBar = (int)Bars(_Symbol, _Period) - 1;
            double execPrice = (trade.ResultPrice() > 0.0) ? trade.ResultPrice() : bid;
            lastEntry = execPrice; isBuyPos = false; isBEActive = false; isTimeoutClose = false;
            tp1Hit = 0; tp2Hit = 0; tp3Hit = 0;
            UpdateDashboard();

            ulong posTicket = GetActivePositionTicket();
            initialSL = sl;                       // holatni saqlash: restartdan keyin tiklanadi
            stTicket  = posTicket;
            stValid   = true;
            SaveState(posTicket);
            NotifyGatewayTradeEvent("OPENED", "SELL", posTicket, execPrice, execPrice, sl,
                                    0.0, lot, 0.0,
                                    "AI ruxsati bilan ochildi (Risk: " + DoubleToString(dynamicRisk, 2) + "%)");
           }
        }
     }
  }
//+------------------------------------------------------------------+