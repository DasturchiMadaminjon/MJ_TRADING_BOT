//+------------------------------------------------------------------+
//| MultiPairPro_Gold.mq5                                            |
//| Ko'p juftlikli Trend + Pullback Expert Advisor                   |
//|                                                                  |
//|  - Bitta grafikka qo'yiladi, bir nechta instrumentni kuzatadi    |
//|  - Portfel riski: umumiy ochiq risk, valyuta ekspozitsiyasi      |
//|  - AI Gateway (/evaluate) + Telegram hodisalari (/trade-event)   |
//|  - Martingale yo'q. Grid yo'q. Zarardan keyin lot oshmaydi.      |
//|  - Profil: 7 juftlik yoki oltin (XAUUSD), bitta tanlov bilan     |
//+------------------------------------------------------------------+
#property copyright "MultiPairPro"
#property version   "1.04"
#property description "OLTIN (XAUUSD) versiyasi: standart profil = Oltin. Trend+Pullback, portfel riski, AI Gateway, Telegram."
#property strict

#include <Trade\Trade.mqh>

#define MAX_SYMBOLS 15

//--- Tayyor profillar (v1.03): bitta tanlov bilan oltinga o'tish
enum EProfile
  {
   PROFILE_INPUTS = 0,   // Kiritilgan sozlamalar (7 juftlik)
   PROFILE_GOLD   = 1    // Oltin XAUUSD (SL 3.5 ATR, ADX 30, alohida magic)
  };

//--- 0. Profil ---------------------------------------------------------
input group "=== 0. Profil ==="
input EProfile        InpProfile      = PROFILE_GOLD;    // Profil: oltin tanlansa 1, 3, 5-bo'limdagi tegishli qiymatlar almashtiriladi

//--- 1. Instrumentlar -------------------------------------------------
input group "=== 1. Instrumentlar ==="
input string          InpSymbols      = "EURUSD,AUDUSD,USDCAD,USDJPY,EURJPY,USDCHF,AUDJPY"; // 7 juftlik, vergul bilan (Oltin profilida e'tiborga olinmaydi)
input string          InpSymbolSuffix = "";          // Broker qo'shimchasi (masalan ".m", "m", "#")
input ENUM_TIMEFRAMES InpSignalTF     = PERIOD_H1;   // Signal TF (RSI, ADX, ATR)
input ENUM_TIMEFRAMES InpTrendTF      = PERIOD_H4;   // Trend TF (EMA)

//--- 2. AI Gateway ----------------------------------------------------
input group "=== 2. AI Risk Gateway va Telegram ==="
input bool    InpUseAiGateway      = true;                                      // Jonli savdoda AI Gateway
input string  InpAiGatewayUrl      = "http://127.0.0.1:8000/evaluate";          // Signal baholash URL
input string  InpAiEventUrl        = "http://127.0.0.1:8000/trade-event";       // Bitim hodisalari URL
input bool    InpNotifyTradeEvents = true;                                      // Hodisalarni Telegramga yuborish
input int     InpAiTimeoutMs       = 6000;                                      // AI kutish vaqti (ms)
input bool    InpFallbackTrade     = false;                                     // AI o'chiq bo'lsa savdo qilsinmi?
input double  InpMaxPriceDriftAtr  = 0.30;                                      // AI kutishida narx siljish chegarasi (ATR)

//--- 3. Signal --------------------------------------------------------
input group "=== 3. Signal ==="
input int     InpFastEMA   = 50;      // Tez EMA (trend TF)
input int     InpSlowEMA   = 200;     // Sekin EMA (trend TF)
input int     InpRsiPeriod = 14;      // RSI davri
input double  InpRsiBuy    = 40.0;    // BUY: RSI shu darajani pastdan kesadi
input double  InpRsiSell   = 60.0;    // SELL: RSI shu darajani yuqoridan kesadi
input int     InpAdxPeriod = 14;      // ADX davri
input double  InpAdxMin    = 20.0;    // Minimal trend kuchi (ADX)
input int     InpAtrPeriod = 14;      // ATR davri

//--- 4. SL / TP / bosqichlar -----------------------------------------
input group "=== 4. SL / TP va bosqichlar (R = SL masofasi) ==="
input double  InpSlAtrMult      = 1.5;    // SL = ATR * shu
input double  InpTp1R           = 1.0;    // 1-bosqich: shu R da 50% yopish + SL breakeven
input double  InpTp2R           = 1.5;    // 2-bosqich: shu R da 25% yopish + SL foydani qulflash
input double  InpTp3R           = 2.5;    // Yakuniy TP (R)
input double  InpLockR2         = 0.5;    // 2-bosqichda SL = kirish + shu R
input int     InpBeBufferPoints = 10;     // Breakeven bufer (punkt), kamida 2 spred
input double  InpTrailAtrMult   = 1.0;    // 2-bosqichdan keyin trailing = ATR * shu (0 = o'chiq)
input int     InpTrailStepPts   = 20;     // SL ni kamida shuncha punktga surish
input bool    InpPartialClose   = true;   // Qisman yopish (lot yetarli bo'lsa)

//--- 5. Risk ----------------------------------------------------------
input group "=== 5. Risk boshqaruvi ==="
input double  InpRiskPercent     = 1.5;   // Bitta savdo riski, % equity
input double  InpHardMaxRiskPct  = 3.0;   // Min lot bilan ruxsat etilgan maks risk, %
input double  InpMaxTotalRiskPct = 5.0;   // Barcha ochiq pozitsiyalar jami riski, %
input int     InpMaxPositions    = 3;     // Bir vaqtda maks pozitsiya (hamma instrument)
input int     InpMaxPerCurrency  = 1;     // Bir valyutaga bir yo'nalishda maks pozitsiya
input double  InpMaxDailyLossPct = 5.0;   // Kunlik maks zarar, % (0 = o'chiq)
input int     InpMaxConsecLosses = 3;     // Kunlik ketma-ket zarar limiti (0 = o'chiq)
input double  InpDailyProfitUsd  = 5.0;   // Kunlik foyda chegarasi, $ (0 = o'chiq). Foyda KAFOLATI emas, faqat yuqori chegara
input bool    InpCloseAtTarget   = true;  // Chegaraga yetganda ochiq pozitsiyalarni yopish (false = faqat yangi savdo to'xtaydi)
input double  InpMaxSpreadAtrFrac= 0.20;  // Maks spred = ATR ning shu ulushi

//--- 6. Vaqt ----------------------------------------------------------
input group "=== 6. Vaqt filtri (broker SERVER vaqti) ==="
input int     InpStartHour         = 8;    // Savdo boshlanish soati
input int     InpEndHour           = 20;   // Savdo tugash soati
input int     InpFridayNoEntryHour = 16;   // Juma: shu soatdan keyin yangi savdo yo'q
input bool    InpCloseFriday       = true; // Juma kechqurun hammasini yopish
input int     InpFridayCloseHour   = 20;   // Juma yopish soati
input int     InpBlackoutFrom      = 0;    // Yangi savdo pauzasi boshlanishi (yangilik uchun). 0/0 = o'chiq
input int     InpBlackoutTo        = 0;    // Pauza tugashi (server soati)

//--- 7. Tizim ---------------------------------------------------------
input group "=== 7. Tizim ==="
input ulong   InpMagic       = 777001;      // Magic raqam
input string  InpComment     = "MPP";       // Order izohi
input int     InpSlippage    = 30;          // Maks sirpanish (punkt)
input int     InpTimerSec    = 1;           // Taymer davri (soniya)
input bool    InpShowPanel   = true;        // Grafikda holat paneli

//--- Global holat ------------------------------------------------------
CTrade   g_trade;
string   g_sym[];
int      g_hFast[], g_hSlow[], g_hRsi[], g_hAdx[], g_hAtr[];
datetime g_lastBar[];
string   g_status[];

//--- Profil bo'yicha amaldagi qiymatlar (input lar o'zgarmas, shuning uchun ish nusxasi)
string   g_symbols  = "";
double   g_slAtr    = 1.5;
double   g_adxMin   = 20.0;
double   g_dailyUsd = 0.0;
ulong    g_magic    = 0;
string   g_comment  = "";
bool     g_finalNames = false;   // true: simvol nomi to'liq (broker qo'shimchasi qo'shilmaydi)
string   g_initError  = "";      // bo'sh emas bo'lsa: robot ishga tushdi, lekin savdo qilmaydi, panelda xato ko'rinadi

//--- Bitta nusxa qulfi (bir terminalda faqat bitta grafik savdo qiladi)
#define LOCK_TTL_SEC 15
string   g_lockOwner = "";
string   g_lockBeat  = "";
bool     g_isMaster  = false;

//+------------------------------------------------------------------+
//| SOF FUNKSIYALAR (terminalga bog'liq emas, tekshiriladi)          |
//+------------------------------------------------------------------+
enum ESig { SIG_SELL = -1, SIG_NONE = 0, SIG_BUY = 1 };

ESig SR_EvaluateSignal(const double emaFast, const double emaSlow, const double close1,
                       const double rsi1, const double rsi2, const double adx,
                       const double rsiBuy, const double rsiSell, const double adxMin)
  {
   if(adx < adxMin)
      return SIG_NONE;
   if(emaFast > emaSlow && close1 > emaSlow && rsi2 < rsiBuy && rsi1 >= rsiBuy)
      return SIG_BUY;
   if(emaFast < emaSlow && close1 < emaSlow && rsi2 > rsiSell && rsi1 <= rsiSell)
      return SIG_SELL;
   return SIG_NONE;
  }

double SR_NormalizeVolume(const double lots, const double minLot, const double maxLot, const double step)
  {
   if(step <= 0.0 || lots <= 0.0)
      return 0.0;
   double v = MathFloor(lots / step + 1e-9) * step;
   if(v < minLot - 1e-12)
      return 0.0;
   if(v > maxLot)
      v = maxLot;
   int digits = (int)MathMax(0.0, MathCeil(-MathLog10(step) - 1e-9));
   return NormalizeDouble(v, digits);
  }

// Lot: risk % bo'yicha; hisoblangan lot < min lot bo'lsa, min lot riski chegaradan oshmasa min lot, aks holda 0.
double SR_LotsFromLoss(const double equity, const double riskPct, const double hardMaxPct,
                       const double lossPerLot, const double minLot, const double maxLot, const double step)
  {
   if(lossPerLot <= 0.0 || equity <= 0.0 || riskPct <= 0.0)
      return 0.0;
   double lots = SR_NormalizeVolume(equity * riskPct / 100.0 / lossPerLot, minLot, maxLot, step);
   if(lots > 0.0)
      return lots;
   if(minLot * lossPerLot <= equity * hardMaxPct / 100.0)
      return SR_NormalizeVolume(minLot, minLot, maxLot, step);
   return 0.0;
  }

double SR_NormalizeToTick(const double price, const double tickSize, const int digits)
  {
   if(tickSize <= 0.0)
      return NormalizeDouble(price, digits);
   return NormalizeDouble(MathRound(price / tickSize) * tickSize, digits);
  }

// Valyuta oyog'i ishorasi: BUY da base +1, quote -1; SELL da teskari
int SR_Leg(const bool isBuy, const bool baseLeg)
  {
   return baseLeg ? (isBuy ? 1 : -1) : (isBuy ? -1 : 1);
  }

// SL faqat foyda tomonga suriladi
bool SR_Better(const bool isBuy, const double cand, const double cur)
  {
   if(cand <= 0.0)
      return false;
   if(cur <= 0.0)
      return true;
   return isBuy ? (cand > cur) : (cand < cur);
  }

bool SR_Reached(const bool isBuy, const double open, const double cur, const double R, const double mult)
  {
   double pd = isBuy ? (cur - open) : (open - cur);
   return (R > 0.0 && pd >= mult * R);
  }

// Holatga qarab maqsad SL. h1: 1-bosqich (BE), h2: 2-bosqich (qulflash + trailing)
double SR_TargetSL(const bool isBuy, const double open, const double cur, const double curSL,
                   const double R, const bool h1, const bool h2,
                   const double beBuf, const double lockR2, const double trailDist)
  {
   double t = curSL;
   if(h1)
     {
      double be = isBuy ? open + beBuf : open - beBuf;
      if(SR_Better(isBuy, be, t))
         t = be;
     }
   if(h2)
     {
      double lk = isBuy ? open + lockR2 * R : open - lockR2 * R;
      if(SR_Better(isBuy, lk, t))
         t = lk;
      if(trailDist > 0.0)
        {
         double tr = isBuy ? cur - trailDist : cur + trailDist;
         if(SR_Better(isBuy, tr, t))
            t = tr;
        }
     }
   return t;
  }

// Kunlik foyda chegarasiga yetildimi (target <= 0 = o'chiq). 1e-9: suzuvchi nuqta xatosiga chidamli
bool SR_TargetReached(const double dayPnl, const double targetUsd)
  {
   return (targetUsd > 0.0 && dayPnl >= targetUsd - 1e-9);
  }

// Profil bo'yicha sozlamalarni almashtiradi (kirish-chiqish parametrlar).
// PROFILE_INPUTS (yoki noma'lum qiymat): hech narsa o'zgarmaydi.
// PROFILE_GOLD: oltin; magic +1 (7 juftlikli nusxadan ajratish), kunlik foyda chegarasi o'chiq.
void SR_ResolveProfile(const EProfile prof, string &symbols, double &slAtr, double &adxMin,
                       double &dailyUsd, ulong &magic, string &comment)
  {
   if(prof != PROFILE_GOLD)
      return;
   symbols  = "XAUUSD";
   slAtr    = 3.5;
   adxMin   = 30.0;
   dailyUsd = 0.0;
   magic    = magic + 1;
   comment  = "MPG";
  }

// Oltin simvoli nomlari (broker nomlashiga qarab; XM da oltin "GOLD"). Ro'yxat tugasa "" qaytadi.
string SR_GoldCandidate(const int i, const string suffix)
  {
   switch(i)
     {
      case 0:  return "XAUUSD" + suffix;
      case 1:  return "GOLD" + suffix;
      case 2:  return "XAUUSD";
      case 3:  return "GOLD";
      case 4:  return "GOLD#";
      case 5:  return "XAUUSD#";
      case 6:  return "XAUUSD.";
      case 7:  return "XAUUSDm";
      case 8:  return "GOLDmicro";
      default: return "";
     }
  }

// Panelni qayta chizish vaqti keldimi. Devor soatiga (GetTickCount64) tayanadi: bozor yopiq/tick yo'q
// bo'lsa ham (TimeCurrent() qotib qoladi yoki 0 bo'ladi) panel chiziladi.
bool SR_PanelDue(const ulong nowMs, const ulong lastMs, const ulong gapMs)
  {
   if(lastMs == 0 || nowMs < lastMs)
      return true;
   return ((nowMs - lastMs) >= gapMs);
  }

// Nom oltinga o'xshaydimi (XAUUSD yoki GOLD so'zi bor)
bool SR_LooksLikeGold(const string name)
  {
   string u = name;
   StringToUpper(u);
   return (StringFind(u, "XAUUSD") >= 0 || StringFind(u, "GOLD") >= 0);
  }

//+------------------------------------------------------------------+
//| Yordamchi funksiyalar                                            |
//+------------------------------------------------------------------+
string TfToString(const ENUM_TIMEFRAMES tf)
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

bool CopyOne(const int handle, const int buffer, const int shift, double &value)
  {
   double b[];
   if(CopyBuffer(handle, buffer, shift, 1, b) != 1)
      return false;
   value = b[0];
   return (value != EMPTY_VALUE);
  }

bool IsMine(void)
  {
   return (ulong)PositionGetInteger(POSITION_MAGIC) == g_magic;
  }

int IndexOf(const string sym)
  {
   for(int i = 0; i < ArraySize(g_sym); i++)
      if(g_sym[i] == sym)
         return i;
   return -1;
  }

// Brokerdagi oltin simvolini topadi. Tartib: 1) grafik oltin bo'lsa o'sha, 2) taniqli nomlar, 3) hamma simvollardan qidirish.
string ResolveGoldSymbol(const string suffix)
  {
   if(SR_LooksLikeGold(_Symbol))
      return _Symbol;
   for(int i = 0; ; i++)
     {
      string c = SR_GoldCandidate(i, suffix);
      if(c == "")
         break;
      if(SymbolSelect(c, true))
         return c;
     }
   string lenient = "";
   int total = SymbolsTotal(false);
   for(int i = 0; i < total; i++)
     {
      string n = SymbolName(i, false);
      if(!SR_LooksLikeGold(n) || !SymbolSelect(n, true))
         continue;
      if(SymbolInfoString(n, SYMBOL_CURRENCY_PROFIT) == "USD")
         return n;
      if(lenient == "")
         lenient = n;
     }
   return lenient;
  }

int CountPositions(void)
  {
   int n = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
      if(PositionGetTicket(i) != 0 && IsMine())
         n++;
   return n;
  }

bool HasPosition(const string sym)
  {
   for(int i = PositionsTotal() - 1; i >= 0; i--)
      if(PositionGetTicket(i) != 0 && IsMine() && PositionGetString(POSITION_SYMBOL) == sym)
         return true;
   return false;
  }

ulong FindTicket(const string sym)
  {
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong t = PositionGetTicket(i);
      if(t != 0 && IsMine() && PositionGetString(POSITION_SYMBOL) == sym)
         return t;
     }
   return 0;
  }

double FloatingProfit(void)
  {
   double sum = 0.0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
      if(PositionGetTicket(i) != 0 && IsMine())
         sum += PositionGetDouble(POSITION_PROFIT) + PositionGetDouble(POSITION_SWAP);
   return sum;
  }

// Ochiq pozitsiyalarning SL urilsa yo'qotiladigan jami puli (SL breakeven dan o'tgan bo'lsa 0)
double OpenRiskMoney(void)
  {
   double risk = 0.0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      if(PositionGetTicket(i) == 0 || !IsMine())
         continue;
      double sl = PositionGetDouble(POSITION_SL);
      if(sl <= 0.0)
         continue;
      bool   isBuy = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY);
      double p = 0.0;
      if(OrderCalcProfit(isBuy ? ORDER_TYPE_BUY : ORDER_TYPE_SELL, PositionGetString(POSITION_SYMBOL),
                         PositionGetDouble(POSITION_VOLUME), PositionGetDouble(POSITION_PRICE_OPEN), sl, p) && p < 0.0)
         risk += -p;
     }
   return risk;
  }

// Bir valyutaga bir yo'nalishda ko'p pozitsiya ochmaslik (EURUSD buy + GBPUSD buy = ikkalasi USD sotish)
bool CurrencyConflict(const string sym, const bool isBuy)
  {
   if(InpMaxPerCurrency <= 0)
      return false;
   string b = SymbolInfoString(sym, SYMBOL_CURRENCY_BASE);
   string q = SymbolInfoString(sym, SYMBOL_CURRENCY_PROFIT);
   int cb = SR_Leg(isBuy, true);
   int cq = SR_Leg(isBuy, false);
   int cntB = 0, cntQ = 0;

   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      if(PositionGetTicket(i) == 0 || !IsMine())
         continue;
      string ps   = PositionGetString(POSITION_SYMBOL);
      bool   pBuy = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY);
      string pb   = SymbolInfoString(ps, SYMBOL_CURRENCY_BASE);
      string pq   = SymbolInfoString(ps, SYMBOL_CURRENCY_PROFIT);
      int    sb   = SR_Leg(pBuy, true);
      int    sq   = SR_Leg(pBuy, false);

      if(pb == b && sb == cb) cntB++;
      if(pq == b && sq == cb) cntB++;
      if(pb == q && sb == cq) cntQ++;
      if(pq == q && sq == cq) cntQ++;
     }
   return (cntB >= InpMaxPerCurrency || cntQ >= InpMaxPerCurrency);
  }

//--- Bosqich bayroqlari (GlobalVariable): restartdan keyin ham saqlanadi
string FlagKey(const ulong ticket, const string f)
  {
   return "MPP_" + IntegerToString((long)ticket) + "_" + f;
  }

void SaveFlags(const ulong ticket, const bool h1, const bool h2)
  {
   GlobalVariableSet(FlagKey(ticket, "h1"), h1 ? 1.0 : 0.0);
   GlobalVariableSet(FlagKey(ticket, "h2"), h2 ? 1.0 : 0.0);
  }

void LoadFlags(const ulong ticket, const bool isBuy, const double open, const double sl, bool &h1, bool &h2)
  {
   if(GlobalVariableCheck(FlagKey(ticket, "h1")))
     {
      h1 = (GlobalVariableGet(FlagKey(ticket, "h1")) > 0.5);
      h2 = (GlobalVariableGet(FlagKey(ticket, "h2")) > 0.5);
      return;
     }
   // Holat yo'q: SL kirishdan foyda tomonda bo'lsa, 1-bosqich o'tgan hisoblanadi
   h1 = (sl > 0.0) && (isBuy ? sl >= open : sl <= open);
   h2 = false;
  }

void DeleteFlags(const ulong ticket)
  {
   GlobalVariableDel(FlagKey(ticket, "h1"));
   GlobalVariableDel(FlagKey(ticket, "h2"));
  }

//+------------------------------------------------------------------+
//| Risk va vaqt darvozalari                                         |
//+------------------------------------------------------------------+
void DayStats(double &closed, int &streak)
  {
   closed = 0.0;
   streak = 0;
   MqlDateTime dt;
   TimeToStruct(TimeCurrent(), dt);
   dt.hour = 0; dt.min = 0; dt.sec = 0;
   if(!HistorySelect(StructToTime(dt), TimeCurrent() + 60))
      return;

   bool streakOpen = true;
   for(int i = HistoryDealsTotal() - 1; i >= 0; i--)
     {
      ulong t = HistoryDealGetTicket(i);
      if(t == 0 || (ulong)HistoryDealGetInteger(t, DEAL_MAGIC) != g_magic)
         continue;
      long type = HistoryDealGetInteger(t, DEAL_TYPE);
      if(type != DEAL_TYPE_BUY && type != DEAL_TYPE_SELL)
         continue;

      double comm = HistoryDealGetDouble(t, DEAL_COMMISSION);
      if(HistoryDealGetInteger(t, DEAL_ENTRY) == DEAL_ENTRY_IN)
        {
         closed += comm;
         continue;
        }
      double p = HistoryDealGetDouble(t, DEAL_PROFIT) + HistoryDealGetDouble(t, DEAL_SWAP) + comm;
      closed += p;
      if(streakOpen)
        {
         if(p < 0.0)
            streak++;
         else if(p > 0.0)
            streakOpen = false;
        }
     }
  }

bool RiskGate(string &reason)
  {
   double closed;
   int    streak;
   DayStats(closed, streak);
   double dayStart = AccountInfoDouble(ACCOUNT_BALANCE) - closed;
   double pnl      = closed + FloatingProfit();

   if(InpMaxDailyLossPct > 0.0 && dayStart > 0.0 && pnl <= -dayStart * InpMaxDailyLossPct / 100.0)
     {
      reason = StringFormat("Kunlik zarar limiti: %.2f (%.1f%%)", pnl, InpMaxDailyLossPct);
      return false;
     }
   if(InpMaxConsecLosses > 0 && streak >= InpMaxConsecLosses)
     {
      reason = StringFormat("%d ta ketma-ket zarar - ertagacha pauza", streak);
      return false;
     }
   if(SR_TargetReached(pnl, g_dailyUsd))
     {
      reason = StringFormat("Kunlik chegara %+.2f$ bajarildi - ertagacha savdo yo'q", pnl);
      return false;
     }
   return true;
  }

bool InSession(string &reason)
  {
   MqlDateTime dt;
   TimeToStruct(TimeCurrent(), dt);

   if(InpStartHour != InpEndHour)
     {
      bool ok = (InpStartHour < InpEndHour) ? (dt.hour >= InpStartHour && dt.hour < InpEndHour)
                                            : (dt.hour >= InpStartHour || dt.hour < InpEndHour);
      if(!ok)
        {
         reason = "Sessiyadan tashqari";
         return false;
        }
     }
   if(dt.day_of_week == 5 && dt.hour >= InpFridayNoEntryHour)
     {
      reason = "Juma: yangi savdo yo'q";
      return false;
     }
   if(InpBlackoutFrom != InpBlackoutTo)
     {
      bool inB = (InpBlackoutFrom < InpBlackoutTo) ? (dt.hour >= InpBlackoutFrom && dt.hour < InpBlackoutTo)
                                                   : (dt.hour >= InpBlackoutFrom || dt.hour < InpBlackoutTo);
      if(inB)
        {
         reason = "Yangilik pauzasi";
         return false;
        }
     }
   return true;
  }

bool TradingGate(string &reason)
  {
   if(!TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) || !MQLInfoInteger(MQL_TRADE_ALLOWED) ||
      !AccountInfoInteger(ACCOUNT_TRADE_EXPERT))
     {
      reason = "AutoTrading o'chiq";
      return false;
     }
   if(!InSession(reason))
      return false;
   return RiskGate(reason);
  }

bool IsFridayClose(void)
  {
   if(!InpCloseFriday)
      return false;
   MqlDateTime dt;
   TimeToStruct(TimeCurrent(), dt);
   return (dt.day_of_week == 5 && dt.hour >= InpFridayCloseHour);
  }

//+------------------------------------------------------------------+
//| JSON va gateway                                                  |
//+------------------------------------------------------------------+
string EscapeJson(string text)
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

double ExtractJsonNumber(const string json, const string key, const double defaultVal)
  {
   string v = ExtractJsonString(json, key);
   if(v == "")
      return defaultVal;
   return StringToDouble(v);
  }

bool PostJson(const string url, const string payload, const int timeoutMs, string &response, int &httpCode)
  {
   char post[], res[];
   string resHeaders;
   int len = StringToCharArray(payload, post, 0, WHOLE_ARRAY, CP_UTF8);
   if(len > 0)
      ArrayResize(post, len - 1);
   ResetLastError();
   httpCode = WebRequest("POST", url, "Content-Type: application/json\r\n", timeoutMs, post, res, resHeaders);
   if(httpCode != 200)
     {
      PrintFormat("[MPP][WEB] %s HTTP %d, Err %d", url, httpCode, GetLastError());
      return false;
     }
   response = CharArrayToString(res, 0, WHOLE_ARRAY, CP_UTF8);
   return true;
  }

void NotifyEvent(const string sym, const string eventType, const string dir, const ulong ticket,
                 const double entry, const double eventPrice, const double newSL,
                 const double closedLots, const double remLots, const double profit, const string note)
  {
   if(MQLInfoInteger(MQL_TESTER) || !InpUseAiGateway || !InpNotifyTradeEvents)
      return;

   int dg = (int)SymbolInfoInteger(sym, SYMBOL_DIGITS);
   string payload = StringFormat(
      "{\"symbol\":\"%s\",\"timeframe\":\"%s\",\"event_type\":\"%s\",\"direction\":\"%s\","
      "\"ticket\":%I64u,\"entry_price\":%s,\"event_price\":%s,\"new_sl\":%s,"
      "\"closed_lots\":%.2f,\"remaining_lots\":%.2f,\"profit_usd\":%.2f,"
      "\"balance\":%.2f,\"equity\":%.2f,\"note\":\"%s\"}",
      sym, TfToString(InpSignalTF), eventType, dir, ticket,
      DoubleToString(entry, dg), DoubleToString(eventPrice, dg), DoubleToString(newSL, dg),
      closedLots, remLots, profit,
      AccountInfoDouble(ACCOUNT_BALANCE), AccountInfoDouble(ACCOUNT_EQUITY), EscapeJson(note));

   string resp;
   int code;
   if(PostJson(InpAiEventUrl, payload, 5000, resp, code))
      PrintFormat("[MPP][EVENT] %s %s yuborildi (P&L %.2f$)", sym, eventType, profit);
  }

// true = savdoga ruxsat. AI faqat riskni KAMAYTIRA oladi, oshira olmaydi.
bool QueryAi(const int idx, const string dir, const double entry, const double sl, const double tp1,
             const double tp3, const double fast, const double slow, const double rsi, const double atr,
             double &approvedRisk)
  {
   string sym = g_sym[idx];
   approvedRisk = InpRiskPercent;

   if(MQLInfoInteger(MQL_TESTER) || !InpUseAiGateway)
     {
      g_status[idx] = "AI o'chiq (texnik)";
      return true;
     }
   g_status[idx] = "AI tekshirmoqda...";

   int dg = (int)SymbolInfoInteger(sym, SYMBOL_DIGITS);
   // Spred ATR ning necha foizi (gateway shu qiymat bo'yicha baholaydi, punkt soniga emas)
   double spreadPrice  = SymbolInfoDouble(sym, SYMBOL_ASK) - SymbolInfoDouble(sym, SYMBOL_BID);
   double spreadAtrPct = (atr > 0.0) ? spreadPrice / atr * 100.0 : 0.0;
   string candles = "[";
   for(int k = 5; k >= 1; k--)
     {
      candles += StringFormat("{\"o\":%s,\"h\":%s,\"l\":%s,\"c\":%s}",
                              DoubleToString(iOpen(sym, InpSignalTF, k), dg),
                              DoubleToString(iHigh(sym, InpSignalTF, k), dg),
                              DoubleToString(iLow(sym, InpSignalTF, k), dg),
                              DoubleToString(iClose(sym, InpSignalTF, k), dg));
      if(k > 1)
         candles += ",";
     }
   candles += "]";

   string payload = StringFormat(
      "{\"symbol\":\"%s\",\"timeframe\":\"%s\",\"direction\":\"%s\","
      "\"entry_price\":%s,\"sl_price\":%s,\"tp1_price\":%s,\"tp3_price\":%s,"
      "\"ema_fast\":%s,\"ema_slow\":%s,\"rsi\":%.2f,\"atr\":%s,"
      "\"spread_points\":%d,\"point\":%s,\"spread_atr_pct\":%.1f,"
      "\"balance\":%.2f,\"equity\":%.2f,\"open_positions\":%d,"
      "\"recent_candles\":%s}",
      sym, TfToString(InpSignalTF), dir,
      DoubleToString(entry, dg), DoubleToString(sl, dg), DoubleToString(tp1, dg), DoubleToString(tp3, dg),
      DoubleToString(fast, dg), DoubleToString(slow, dg), rsi, DoubleToString(atr, dg),
      (int)SymbolInfoInteger(sym, SYMBOL_SPREAD), DoubleToString(SymbolInfoDouble(sym, SYMBOL_POINT), 8),
      spreadAtrPct, AccountInfoDouble(ACCOUNT_BALANCE),
      AccountInfoDouble(ACCOUNT_EQUITY), CountPositions(), candles);

   string resp;
   int code;
   if(!PostJson(InpAiGatewayUrl, payload, InpAiTimeoutMs, resp, code))
     {
      g_status[idx] = "AI xato (HTTP " + IntegerToString(code) + ")";
      return InpFallbackTrade;
     }

   string decision = ExtractJsonString(resp, "decision");
   StringTrimLeft(decision);
   StringTrimRight(decision);
   StringToUpper(decision);
   double aiRisk   = ExtractJsonNumber(resp, "risk_percent", InpRiskPercent);
   string provider = ExtractJsonString(resp, "provider_used");
   string reason   = ExtractJsonString(resp, "reason");
   PrintFormat("[MPP][AI] %s [%s] Qaror: %s | Risk: %.2f%% | Sabab: %s", sym, provider, decision, aiRisk, reason);

   if(decision == "APPROVE")
     {
      approvedRisk = MathMin(InpRiskPercent, MathMax(0.1, aiRisk));
      g_status[idx] = "AI APPROVE (" + provider + ")";
      return true;
     }
   g_status[idx] = "AI REJECT (" + provider + ")";
   return false;
  }

//+------------------------------------------------------------------+
//| Signal o'qish                                                    |
//+------------------------------------------------------------------+
bool ReadSignal(const int i, ESig &sig, double &atr, double &fast, double &slow, double &rsi1)
  {
   sig = SIG_NONE;
   if(BarsCalculated(g_hFast[i]) <= 0 || BarsCalculated(g_hSlow[i]) <= 0 || BarsCalculated(g_hRsi[i]) <= 0 ||
      BarsCalculated(g_hAdx[i]) <= 0 || BarsCalculated(g_hAtr[i]) <= 0)
      return false;

   double rsi2, adx;
   if(!CopyOne(g_hFast[i], 0, 1, fast) || !CopyOne(g_hSlow[i], 0, 1, slow) ||
      !CopyOne(g_hRsi[i], 0, 1, rsi1)  || !CopyOne(g_hRsi[i], 0, 2, rsi2)  ||
      !CopyOne(g_hAdx[i], 0, 1, adx)   || !CopyOne(g_hAtr[i], 0, 1, atr)   || atr <= 0.0)
      return false;

   double close1 = iClose(g_sym[i], InpSignalTF, 1);
   if(close1 <= 0.0)
      return false;

   sig = SR_EvaluateSignal(fast, slow, close1, rsi1, rsi2, adx, InpRsiBuy, InpRsiSell, g_adxMin);
   return true;
  }

//+------------------------------------------------------------------+
//| Savdo ochish                                                     |
//+------------------------------------------------------------------+
void OpenTrade(const int idx, const ESig sig, const double atr, const double fast,
               const double slow, const double rsi)
  {
   string sym   = g_sym[idx];
   bool   isBuy = (sig == SIG_BUY);
   string dir   = isBuy ? "BUY" : "SELL";

   double point = SymbolInfoDouble(sym, SYMBOL_POINT);
   double tick  = SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_SIZE);
   int    dg    = (int)SymbolInfoInteger(sym, SYMBOL_DIGITS);
   double ask   = SymbolInfoDouble(sym, SYMBOL_ASK);
   double bid   = SymbolInfoDouble(sym, SYMBOL_BID);
   double stops = (double)SymbolInfoInteger(sym, SYMBOL_TRADE_STOPS_LEVEL) * point;
   double price = isBuy ? ask : bid;

   double slDist = MathMax(atr * g_slAtr, stops + (ask - bid) + 2.0 * point);
   double sl  = SR_NormalizeToTick(isBuy ? price - slDist : price + slDist, tick, dg);
   double tp1 = SR_NormalizeToTick(isBuy ? price + slDist * InpTp1R : price - slDist * InpTp1R, tick, dg);
   double tp3 = SR_NormalizeToTick(isBuy ? price + slDist * InpTp3R : price - slDist * InpTp3R, tick, dg);

   //--- AI (kutish paytida narx siljishi mumkin)
   double dynRisk = InpRiskPercent;
   if(!QueryAi(idx, dir, price, sl, tp1, tp3, fast, slow, rsi, atr, dynRisk))
      return;

   double now = isBuy ? SymbolInfoDouble(sym, SYMBOL_ASK) : SymbolInfoDouble(sym, SYMBOL_BID);
   if(MathAbs(now - price) > atr * InpMaxPriceDriftAtr)
     {
      g_status[idx] = "Bekor: narx siljidi";
      PrintFormat("[MPP][TRADE] %s %s bekor: AI kutishida narx siljidi", sym, dir);
      return;
     }
   price = now;
   sl  = SR_NormalizeToTick(isBuy ? price - slDist : price + slDist, tick, dg);
   tp3 = SR_NormalizeToTick(isBuy ? price + slDist * InpTp3R : price - slDist * InpTp3R, tick, dg);

   //--- Lot (broker qoidalari bilan)
   double profit1 = 0.0;
   if(!OrderCalcProfit(isBuy ? ORDER_TYPE_BUY : ORDER_TYPE_SELL, sym, 1.0, price, sl, profit1))
     {
      g_status[idx] = "Risk hisoblanmadi";
      return;
     }
   double lossPerLot = MathAbs(profit1);
   double equity = AccountInfoDouble(ACCOUNT_EQUITY);
   double lots = SR_LotsFromLoss(equity, dynRisk, InpHardMaxRiskPct, lossPerLot,
                                 SymbolInfoDouble(sym, SYMBOL_VOLUME_MIN),
                                 SymbolInfoDouble(sym, SYMBOL_VOLUME_MAX),
                                 SymbolInfoDouble(sym, SYMBOL_VOLUME_STEP));
   if(lots <= 0.0)
     {
      g_status[idx] = StringFormat("O'tkazildi: min lot riski > %.1f%%", InpHardMaxRiskPct);
      PrintFormat("[MPP][TRADE] %s o'tkazildi: min lot riski %.2f$ > %.1f%% equity (%.2f$)",
                  sym, SymbolInfoDouble(sym, SYMBOL_VOLUME_MIN) * lossPerLot, InpHardMaxRiskPct, equity);
      return;
     }

   //--- Portfel: jami ochiq risk
   double thisRisk = lots * lossPerLot;
   double openRisk = OpenRiskMoney();
   if(openRisk + thisRisk > equity * InpMaxTotalRiskPct / 100.0)
     {
      g_status[idx] = "Jami risk limiti";
      PrintFormat("[MPP][TRADE] %s o'tkazildi: jami risk %.2f$ + %.2f$ > %.1f%% equity",
                  sym, openRisk, thisRisk, InpMaxTotalRiskPct);
      return;
     }

   //--- Marja
   double margin = 0.0;
   if(!OrderCalcMargin(isBuy ? ORDER_TYPE_BUY : ORDER_TYPE_SELL, sym, lots, price, margin) ||
      margin > AccountInfoDouble(ACCOUNT_MARGIN_FREE) * 0.9)
     {
      g_status[idx] = "Marja yetarli emas";
      return;
     }

   //--- Order
   g_trade.SetTypeFillingBySymbol(sym);
   bool ok = isBuy ? g_trade.Buy(lots, sym, price, sl, tp3, g_comment)
                   : g_trade.Sell(lots, sym, price, sl, tp3, g_comment);
   uint rc = g_trade.ResultRetcode();
   if(!ok || (rc != TRADE_RETCODE_DONE && rc != TRADE_RETCODE_PLACED))
     {
      g_status[idx] = StringFormat("Order xatosi %u", rc);
      PrintFormat("[MPP][TRADE] %s %s xato: %u %s", sym, dir, rc, g_trade.ResultRetcodeDescription());
      return;
     }

   double execPrice = (g_trade.ResultPrice() > 0.0) ? g_trade.ResultPrice() : price;
   ulong  ticket    = FindTicket(sym);
   SaveFlags(ticket, false, false);
   g_status[idx] = StringFormat("%s ochildi %.2f lot", dir, lots);
   PrintFormat("[MPP][TRADE] %s %s %.2f lot @ %s | SL=%s TP=%s | risk %.2f$",
               sym, dir, lots, DoubleToString(execPrice, dg), DoubleToString(sl, dg),
               DoubleToString(tp3, dg), thisRisk);

   NotifyEvent(sym, "OPENED", dir, ticket, execPrice, execPrice, sl, 0.0, lots, 0.0,
               "AI ruxsati bilan ochildi (Risk: " + DoubleToString(dynRisk, 2) + "%)");
  }

//+------------------------------------------------------------------+
//| Bitta instrumentni kuzatish (yangi H1 sham ochilganda)           |
//+------------------------------------------------------------------+
void ScanSymbol(const int i)
  {
   string sym = g_sym[i];
   datetime t = iTime(sym, InpSignalTF, 0);
   if(t == 0 || t == g_lastBar[i])
      return;
   g_lastBar[i] = t;

   if(HasPosition(sym))                         { g_status[i] = "Pozitsiya ochiq"; return; }
   if(CountPositions() >= InpMaxPositions)      { g_status[i] = "Pozitsiya limiti"; return; }

   ESig sig;
   double atr, fast, slow, rsi;
   if(!ReadSignal(i, sig, atr, fast, slow, rsi))  { g_status[i] = "Indikator tayyor emas"; return; }
   if(sig == SIG_NONE)                          { g_status[i] = "Signal kutilmoqda"; return; }

   double spread = SymbolInfoDouble(sym, SYMBOL_ASK) - SymbolInfoDouble(sym, SYMBOL_BID);
   if(InpMaxSpreadAtrFrac > 0.0 && spread > atr * InpMaxSpreadAtrFrac)
     {
      g_status[i] = "Spred katta";
      return;
     }
   if(CurrencyConflict(sym, sig == SIG_BUY))
     {
      g_status[i] = "Valyuta konflikti";
      return;
     }
   OpenTrade(i, sig, atr, fast, slow, rsi);
  }

//+------------------------------------------------------------------+
//| Ochiq pozitsiyalarni boshqarish                                  |
//+------------------------------------------------------------------+
double ClosePartial(const ulong ticket, const string sym, const double curVol, const double ratio, double &realized)
  {
   realized = 0.0;
   if(!InpPartialClose)
      return 0.0;
   double minLot = SymbolInfoDouble(sym, SYMBOL_VOLUME_MIN);
   double step   = SymbolInfoDouble(sym, SYMBOL_VOLUME_STEP);
   if(curVol <= minLot || step <= 0.0)
      return 0.0;

   double v = MathFloor(curVol * ratio / step + 1e-9) * step;
   int digits = (int)MathMax(0.0, MathCeil(-MathLog10(step) - 1e-9));
   v = NormalizeDouble(v, digits);
   if(v < minLot || (curVol - v) < minLot)
      return 0.0;

   if(!g_trade.PositionClosePartial(ticket, v))
      return 0.0;
   ulong d = g_trade.ResultDeal();
   if(d > 0 && HistoryDealSelect(d))
      realized = HistoryDealGetDouble(d, DEAL_PROFIT) + HistoryDealGetDouble(d, DEAL_SWAP) +
                 HistoryDealGetDouble(d, DEAL_COMMISSION);
   return v;
  }

double TargetFor(const string sym, const bool isBuy, const double open, const double cur, const double sl,
                 const double R, const bool h1, const bool h2)
  {
   double point = SymbolInfoDouble(sym, SYMBOL_POINT);
   double tick  = SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_SIZE);
   int    dg    = (int)SymbolInfoInteger(sym, SYMBOL_DIGITS);
   int    spr   = (int)SymbolInfoInteger(sym, SYMBOL_SPREAD);
   double beBuf = (double)MathMax(InpBeBufferPoints, 2 * spr) * point;

   double atr = 0.0;
   int idx = IndexOf(sym);
   if(idx >= 0)
      CopyOne(g_hAtr[idx], 0, 1, atr);
   double trailDist = (InpTrailAtrMult > 0.0 && atr > 0.0) ? atr * InpTrailAtrMult : 0.0;

   double t = SR_TargetSL(isBuy, open, cur, sl, R, h1, h2, beBuf, InpLockR2, trailDist);
   return SR_NormalizeToTick(t, tick, dg);
  }

void ManageAll(void)
  {
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0 || !IsMine())
         continue;

      string sym   = PositionGetString(POSITION_SYMBOL);
      bool   isBuy = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY);
      double open  = PositionGetDouble(POSITION_PRICE_OPEN);
      double sl    = PositionGetDouble(POSITION_SL);
      double tp    = PositionGetDouble(POSITION_TP);
      double vol   = PositionGetDouble(POSITION_VOLUME);
      if(tp <= 0.0 || InpTp3R <= 0.0)
         continue;                                   // TP qo'lda o'zgartirilgan - tegmaymiz

      double R = MathAbs(tp - open) / InpTp3R;       // 1R yakuniy TP dan tiklanadi (restartga chidamli)
      if(R <= 0.0)
         continue;

      double bid = SymbolInfoDouble(sym, SYMBOL_BID);
      double ask = SymbolInfoDouble(sym, SYMBOL_ASK);
      if(bid <= 0.0 || ask <= 0.0)
         continue;
      double cur = isBuy ? bid : ask;
      string dir = isBuy ? "BUY" : "SELL";

      bool h1, h2;
      LoadFlags(ticket, isBuy, open, sl, h1, h2);

      //--- 1-bosqich: 50% yopish + SL breakeven
      if(!h1 && SR_Reached(isBuy, open, cur, R, InpTp1R))
        {
         h1 = true;
         SaveFlags(ticket, h1, h2);
         double pr = 0.0;
         double cv = ClosePartial(ticket, sym, vol, 0.50, pr);
         double rv = PositionSelectByTicket(ticket) ? PositionGetDouble(POSITION_VOLUME) : vol;
         double nsl = TargetFor(sym, isBuy, open, cur, sl, R, h1, h2);
         NotifyEvent(sym, "TP1_PARTIAL", dir, ticket, open, cur, SR_Better(isBuy, nsl, sl) ? nsl : sl, cv, rv, pr,
                     cv > 0.0 ? "50% foyda olindi, SL breakeven ga o'tdi"
                              : "1-bosqich yetildi (min lot saqlandi), SL breakeven ga o'tdi");
         vol = rv;
        }

      //--- 2-bosqich: yana 25% yopish + foydani qulflash + trailing
      if(h1 && !h2 && SR_Reached(isBuy, open, cur, R, InpTp2R))
        {
         h2 = true;
         SaveFlags(ticket, h1, h2);
         double pr = 0.0;
         double cv = ClosePartial(ticket, sym, vol, 0.50, pr);
         double rv = PositionSelectByTicket(ticket) ? PositionGetDouble(POSITION_VOLUME) : vol;
         if(PositionSelectByTicket(ticket))
            sl = PositionGetDouble(POSITION_SL);
         double nsl = TargetFor(sym, isBuy, open, cur, sl, R, h1, h2);
         NotifyEvent(sym, "TP2_PARTIAL", dir, ticket, open, cur, SR_Better(isBuy, nsl, sl) ? nsl : sl, cv, rv, pr,
                     cv > 0.0 ? "25% foyda olindi, SL foydani qulfladi, trailing yoqildi"
                              : "2-bosqich yetildi, SL foydani qulfladi, trailing yoqildi");
        }

      //--- SL ni siljitish (har tikda qayta urinadi)
      if(!PositionSelectByTicket(ticket))
         continue;
      sl = PositionGetDouble(POSITION_SL);
      tp = PositionGetDouble(POSITION_TP);

      double point   = SymbolInfoDouble(sym, SYMBOL_POINT);
      double tick    = SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_SIZE);
      double minDist = (double)MathMax(SymbolInfoInteger(sym, SYMBOL_TRADE_STOPS_LEVEL),
                                       SymbolInfoInteger(sym, SYMBOL_TRADE_FREEZE_LEVEL)) * point;
      double minStep = MathMax(tick, InpTrailStepPts * point);

      double target = TargetFor(sym, isBuy, open, cur, sl, R, h1, h2);
      if(!SR_Better(isBuy, target, sl))
         continue;
      if(sl > 0.0 && MathAbs(target - sl) < minStep)
         continue;
      if(isBuy ? (target > bid - minDist) : (target < ask + minDist))
         continue;

      g_trade.SetDeviationInPoints(InpSlippage);
      if(g_trade.PositionModify(ticket, target, tp))
         PrintFormat("[MPP][POS] %s #%I64u SL %.5f -> %.5f", sym, ticket, sl, target);
      else
         PrintFormat("[MPP][POS] %s #%I64u SL o'zgarmadi: %u %s", sym, ticket,
                     g_trade.ResultRetcode(), g_trade.ResultRetcodeDescription());
     }
  }

void CloseAll(const string why)
  {
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0 || !IsMine())
         continue;
      string sym = PositionGetString(POSITION_SYMBOL);
      if(g_trade.PositionClose(ticket))
         PrintFormat("[MPP][POS] %s #%I64u yopildi: %s", sym, ticket, why);
      else
         PrintFormat("[MPP][POS] %s #%I64u yopilmadi: %u", sym, ticket, g_trade.ResultRetcode());
     }
  }

//+------------------------------------------------------------------+
//| Panel: fonli OBJ_LABEL (Comment() shamlar ostida qolib ketardi)  |
//+------------------------------------------------------------------+
#define PNL_PREFIX "MPP_PNL_"

void PanelBackground(const int w, const int h)
  {
   string name = PNL_PREFIX + "BG";
   if(ObjectFind(0, name) < 0)
     {
      ObjectCreate(0, name, OBJ_RECTANGLE_LABEL, 0, 0, 0);
      ObjectSetInteger(0, name, OBJPROP_CORNER, CORNER_LEFT_UPPER);
      ObjectSetInteger(0, name, OBJPROP_XDISTANCE, 6);
      ObjectSetInteger(0, name, OBJPROP_YDISTANCE, 22);
      ObjectSetInteger(0, name, OBJPROP_BGCOLOR, C'16,20,28');
      ObjectSetInteger(0, name, OBJPROP_BORDER_TYPE, BORDER_FLAT);
      ObjectSetInteger(0, name, OBJPROP_COLOR, C'70,80,100');
      ObjectSetInteger(0, name, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, name, OBJPROP_HIDDEN, true);
      ObjectSetInteger(0, name, OBJPROP_BACK, false);
     }
   ObjectSetInteger(0, name, OBJPROP_XSIZE, w);
   ObjectSetInteger(0, name, OBJPROP_YSIZE, h);
  }

void PanelLabel(const int row, const string text, const color clr)
  {
   string name = PNL_PREFIX + "L" + IntegerToString(row);
   if(ObjectFind(0, name) < 0)
     {
      ObjectCreate(0, name, OBJ_LABEL, 0, 0, 0);
      ObjectSetInteger(0, name, OBJPROP_CORNER, CORNER_LEFT_UPPER);
      ObjectSetInteger(0, name, OBJPROP_ANCHOR, ANCHOR_LEFT_UPPER);
      ObjectSetInteger(0, name, OBJPROP_FONTSIZE, 9);
      ObjectSetString(0, name, OBJPROP_FONT, "Consolas");
      ObjectSetInteger(0, name, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, name, OBJPROP_HIDDEN, true);
      ObjectSetInteger(0, name, OBJPROP_BACK, false);
     }
   ObjectSetInteger(0, name, OBJPROP_XDISTANCE, 14);
   ObjectSetInteger(0, name, OBJPROP_YDISTANCE, 28 + row * 16);
   ObjectSetInteger(0, name, OBJPROP_COLOR, clr);
   ObjectSetString(0, name, OBJPROP_TEXT, text);
  }

void PanelDelete(void)
  {
   ObjectsDeleteAll(0, PNL_PREFIX);
  }

void PanelAdd(string &lines[], color &cols[], const string text, const color clr)
  {
   int n = ArraySize(lines);
   ArrayResize(lines, n + 1);
   ArrayResize(cols, n + 1);
   lines[n] = text;
   cols[n]  = clr;
  }

color StatusColor(const string st)
  {
   if(StringFind(st, "APPROVE") >= 0 || StringFind(st, "ochildi") >= 0)
      return clrLime;
   if(StringFind(st, "REJECT") >= 0 || StringFind(st, "xato") >= 0 || StringFind(st, "Bekor") >= 0)
      return clrTomato;
   if(StringFind(st, "Pozitsiya ochiq") >= 0)
      return clrDeepSkyBlue;
   if(StringFind(st, "Signal kutilmoqda") >= 0)
      return clrLightGray;
   return clrKhaki;                                // boshqa: limit, spred, konflikt va h.k.
  }

void UpdatePanel(const string gateReason)
  {
   if(!InpShowPanel || (MQLInfoInteger(MQL_TESTER) && !MQLInfoInteger(MQL_VISUAL_MODE)))
      return;                                           // oddiy testerda panel yo'q, vizual rejimda ko'rinadi
   static ulong last = 0;
   static int   prevRows = 0;
   ulong nowMs = GetTickCount64();
   if(!SR_PanelDue(nowMs, last, 2000))
      return;
   last = nowMs;
   datetime now = TimeTradeServer();                    // tick bo'lmasa ham taxminiy server vaqti
   if(now == 0)
      now = TimeCurrent();

   double closed;
   int    streak;
   DayStats(closed, streak);
   double pnl = closed + FloatingProfit();
   double eq  = AccountInfoDouble(ACCOUNT_EQUITY);
   double riskPct = (eq > 0.0) ? OpenRiskMoney() / eq * 100.0 : 0.0;

   string lines[];
   color  cols[];
   PanelAdd(lines, cols, StringFormat("MultiPairPro v1.04%s  |  Server: %s", (InpProfile == PROFILE_GOLD ? " [OLTIN]" : ""),
                                      TimeToString(now, TIME_MINUTES)), clrGold);
   PanelAdd(lines, cols, StringFormat("Balans: %.2f   Equity: %.2f %s", AccountInfoDouble(ACCOUNT_BALANCE), eq,
                                      AccountInfoString(ACCOUNT_CURRENCY)), clrWhite);
   string tgtTxt = (g_dailyUsd > 0.0) ? StringFormat("%.2f", g_dailyUsd) : "yo'q";
   PanelAdd(lines, cols, StringFormat("Bugun: %+.2f / chegara %s   Zarar seriyasi: %d/%d", pnl, tgtTxt, streak,
                                      InpMaxConsecLosses),
            (pnl < 0.0 ? clrTomato : (SR_TargetReached(pnl, g_dailyUsd) ? clrLime : clrWhite)));
   PanelAdd(lines, cols, StringFormat("Pozitsiya: %d/%d   Ochiq risk: %.1f%%/%.1f%%", CountPositions(),
                                      InpMaxPositions, riskPct, InpMaxTotalRiskPct), clrWhite);
   PanelAdd(lines, cols, "Holat: " + (gateReason == "" ? "savdoga tayyor" : gateReason),
            (gateReason == "" ? clrLime : clrOrange));
   PanelAdd(lines, cols, "----------------------------------------", clrDimGray);
   for(int i = 0; i < ArraySize(g_sym); i++)
      PanelAdd(lines, cols, StringFormat("%-8s %s", g_sym[i], g_status[i]), StatusColor(g_status[i]));

   int rows = ArraySize(lines);
   int maxLen = 0;
   for(int r = 0; r < rows; r++)
      maxLen = MathMax(maxLen, StringLen(lines[r]));

   PanelBackground(maxLen * 8 + 28, rows * 16 + 14);       // fon avval yaratiladi, yozuvlar uning USTIDA
   for(int r = 0; r < rows; r++)
      PanelLabel(r, lines[r], cols[r]);
   for(int r = rows; r < prevRows; r++)                    // ortiqcha qatorlarni o'chirish
      ObjectDelete(0, PNL_PREFIX + "L" + IntegerToString(r));
   prevRows = rows;
   ChartRedraw(0);
  }

//+------------------------------------------------------------------+
//| Hodisalar                                                        |
//+------------------------------------------------------------------+
bool ValidateInputs(void)
  {
   string err = "";
   if(InpFastEMA <= 1 || InpSlowEMA <= InpFastEMA)              err = "FastEMA < SlowEMA bo'lishi shart";
   else if(InpRiskPercent <= 0.0 || InpRiskPercent > 5.0)       err = "RiskPercent 0..5 oralig'ida";
   else if(InpHardMaxRiskPct < InpRiskPercent)                  err = "HardMaxRiskPct >= RiskPercent";
   else if(InpMaxTotalRiskPct < InpHardMaxRiskPct)              err = "MaxTotalRiskPct >= HardMaxRiskPct";
   else if(InpSlAtrMult <= 0.0 || InpTp3R <= 0.0)               err = "SlAtrMult va Tp3R > 0";
   else if(!(InpTp1R > 0.0 && InpTp1R < InpTp2R && InpTp2R < InpTp3R)) err = "0 < Tp1R < Tp2R < Tp3R";
   else if(InpRsiBuy <= 0.0 || InpRsiSell >= 100.0 || InpRsiBuy >= InpRsiSell) err = "0 < RsiBuy < RsiSell < 100";
   else if(InpMaxPositions < 1)                                 err = "MaxPositions >= 1";
   else if(InpDailyProfitUsd < 0.0)                             err = "DailyProfitUsd >= 0 (0 = o'chiq)";
   else if(InpTimerSec < 1)                                     err = "TimerSec >= 1";
   if(err != "")
     {
      PrintFormat("[MPP][INIT] Noto'g'ri parametr: %s", err);
      return false;
     }
   return true;
  }

//+------------------------------------------------------------------+
//| BITTA NUSXA QULFI                                                |
//| Robot bir nechta grafikka qo'yilsa, har bir nusxa barcha         |
//| juftliklarni skanerlab savdo va Telegramni takrorlaydi. Shuning  |
//| uchun faqat bitta ("asosiy") nusxa ishlaydi, qolganlari ZAXIRA.  |
//| Qulf GlobalVariable + yurak urishi (heartbeat) orqali ishlaydi.  |
//+------------------------------------------------------------------+
double InstanceToken()
  {
   return (double)(ChartID() % 2147483647);       // double da aniq saqlanadigan son
  }

bool AcquireLock()
  {
   if(MQLInfoInteger(MQL_TESTER))
      return true;                                // Testerda qulf kerak emas

   double me  = InstanceToken();
   double now = (double)TimeLocal();

   if(!GlobalVariableCheck(g_lockOwner) || !GlobalVariableCheck(g_lockBeat))
     {
      GlobalVariableSet(g_lockOwner, me);
      GlobalVariableSet(g_lockBeat, now);
      return (GlobalVariableGet(g_lockOwner) == me);
     }

   double owner = GlobalVariableGet(g_lockOwner);
   if(owner == me)
     {
      GlobalVariableSet(g_lockBeat, now);         // yurak urishi
      return true;
     }

   double beat = GlobalVariableGet(g_lockBeat);
   if(now - beat > LOCK_TTL_SEC || beat > now + 60.0)
     {
      // Eski egasi javob bermayapti (grafik yopilgan/terminal qayta ishga tushgan): atomik egallash
      if(GlobalVariableSetOnCondition(g_lockOwner, me, owner))
        {
         GlobalVariableSet(g_lockBeat, now);
         return true;
        }
     }
   return false;
  }

void ReleaseLock()
  {
   if(MQLInfoInteger(MQL_TESTER) || g_lockOwner == "")
      return;
   if(GlobalVariableCheck(g_lockOwner) && GlobalVariableGet(g_lockOwner) == InstanceToken())
     {
      GlobalVariableDel(g_lockOwner);
      GlobalVariableDel(g_lockBeat);
     }
  }

int OnInit(void)
  {
   if(!ValidateInputs())
      return INIT_PARAMETERS_INCORRECT;

   //--- Profil: amaldagi qiymatlar (input lar o'zgarmas)
   g_symbols  = InpSymbols;
   g_slAtr    = InpSlAtrMult;
   g_adxMin   = InpAdxMin;
   g_dailyUsd = InpDailyProfitUsd;
   g_magic    = InpMagic;
   g_comment  = InpComment;
   SR_ResolveProfile(InpProfile, g_symbols, g_slAtr, g_adxMin, g_dailyUsd, g_magic, g_comment);
   g_finalNames = false;
   g_initError  = "";
   if(InpProfile == PROFILE_GOLD)
     {
      string gs = ResolveGoldSymbol(InpSymbolSuffix);
      if(gs != "")
        {
         g_symbols    = gs;
         g_finalNames = true;                           // to'liq nom: qo'shimcha qo'shilmaydi
        }
     }
   PrintFormat("[MPP][PROFIL] %s | instrument: %s | SL=%.1f ATR | ADX>=%.0f | kunlik chegara=%.2f$ | magic=%I64u",
               (InpProfile == PROFILE_GOLD ? "OLTIN" : "KIRITILGAN"), g_symbols, g_slAtr, g_adxMin, g_dailyUsd, g_magic);

   if(InpProfile == PROFILE_GOLD)
      PrintFormat("[MPP][OLTIN] simvol=%s | kontrakt=%.2f | min lot=%.2f | lot qadami=%.2f | tick qiymati=%.4f",
                  g_symbols, SymbolInfoDouble(g_symbols, SYMBOL_TRADE_CONTRACT_SIZE),
                  SymbolInfoDouble(g_symbols, SYMBOL_VOLUME_MIN), SymbolInfoDouble(g_symbols, SYMBOL_VOLUME_STEP),
                  SymbolInfoDouble(g_symbols, SYMBOL_TRADE_TICK_VALUE));

   string lockBase = "MPP_LOCK_" + IntegerToString((long)g_magic) + "_" +
                     IntegerToString((long)AccountInfoInteger(ACCOUNT_LOGIN));
   g_lockOwner = lockBase + "_o";
   g_lockBeat  = lockBase + "_b";
   g_isMaster  = false;

   //--- Instrumentlar ro'yxati
   string parts[];
   int cnt = StringSplit(g_symbols, (ushort)',', parts);
   ArrayResize(g_sym, 0);
   for(int k = 0; k < cnt && ArraySize(g_sym) < MAX_SYMBOLS; k++)
     {
      string s = parts[k];
      StringTrimLeft(s);
      StringTrimRight(s);
      if(s == "")
         continue;
      if(!g_finalNames)
         s += InpSymbolSuffix;
      if(IndexOf(s) >= 0)
         continue;
      if(!SymbolSelect(s, true))
        {
         PrintFormat("[MPP][INIT] %s topilmadi (broker qo'shimchasini tekshiring) - o'tkazib yuborildi", s);
         continue;
        }
      if((ENUM_SYMBOL_TRADE_MODE)SymbolInfoInteger(s, SYMBOL_TRADE_MODE) == SYMBOL_TRADE_MODE_DISABLED)
        {
         PrintFormat("[MPP][INIT] %s savdo uchun yopiq - o'tkazib yuborildi", s);
         continue;
        }
      int n = ArraySize(g_sym);
      ArrayResize(g_sym, n + 1);
      g_sym[n] = s;
     }

   int total = ArraySize(g_sym);
   if(total == 0)
     {
      // Jimgina yiqilmaymiz: robot yuklangan holda qoladi, panelda va Alert oynasida sabab ko'rinadi
      g_initError = (InpProfile == PROFILE_GOLD)
                    ? "XATO: oltin simvoli topilmadi (XAUUSD/GOLD). Market Watch'dagi nomni tekshiring"
                    : "XATO: instrument topilmadi. Nomlar va InpSymbolSuffix ni tekshiring";
      Print("[MPP][INIT] ", g_initError);
      Alert("[MultiPairPro] ", g_initError);
      EventSetTimer(InpTimerSec);
      UpdatePanel(g_initError);
      return INIT_SUCCEEDED;
     }

   ArrayResize(g_hFast, total); ArrayResize(g_hSlow, total); ArrayResize(g_hRsi, total);
   ArrayResize(g_hAdx, total);  ArrayResize(g_hAtr, total);
   ArrayResize(g_lastBar, total); ArrayResize(g_status, total);

   for(int i = 0; i < total; i++)
     {
      string s = g_sym[i];
      g_hFast[i] = iMA(s, InpTrendTF, InpFastEMA, 0, MODE_EMA, PRICE_CLOSE);
      g_hSlow[i] = iMA(s, InpTrendTF, InpSlowEMA, 0, MODE_EMA, PRICE_CLOSE);
      g_hRsi[i]  = iRSI(s, InpSignalTF, InpRsiPeriod, PRICE_CLOSE);
      g_hAdx[i]  = iADX(s, InpSignalTF, InpAdxPeriod);
      g_hAtr[i]  = iATR(s, InpSignalTF, InpAtrPeriod);
      if(g_hFast[i] == INVALID_HANDLE || g_hSlow[i] == INVALID_HANDLE || g_hRsi[i] == INVALID_HANDLE ||
         g_hAdx[i] == INVALID_HANDLE || g_hAtr[i] == INVALID_HANDLE)
        {
         PrintFormat("[MPP][INIT] %s indikatorlari yaratilmadi, xato=%d", s, GetLastError());
         return INIT_FAILED;
        }
      g_lastBar[i] = iTime(s, InpSignalTF, 0);   // ishga tushganda eski signal bilan kirmaymiz
      g_status[i]  = "Signal kutilmoqda";
     }

   g_trade.SetExpertMagicNumber(g_magic);
   g_trade.SetDeviationInPoints(InpSlippage);

   if(!EventSetTimer(InpTimerSec))
     {
      Print("[MPP][INIT] Taymer o'rnatilmadi");
      return INIT_FAILED;
     }

   string list = "";
   for(int i = 0; i < total; i++)
      list += (i > 0 ? "," : "") + g_sym[i];
   PrintFormat("[MPP][INIT] %d instrument: %s | Signal TF=%s | Trend TF=%s | Risk=%.1f%% | Balans=%.2f",
               total, list, TfToString(InpSignalTF), TfToString(InpTrendTF), InpRiskPercent,
               AccountInfoDouble(ACCOUNT_BALANCE));

   g_isMaster = AcquireLock();
   if(g_isMaster)
      PrintFormat("[MPP][LOCK] %s: bu nusxa ASOSIY - savdo qiladi", _Symbol);
   else
      PrintFormat("[MPP][LOCK] %s: ZAXIRA rejimi - robot boshqa grafikda allaqachon ishlayapti, bu nusxa savdo QILMAYDI", _Symbol);
   UpdatePanel(g_isMaster ? "Ishga tushdi, signal kutilmoqda" : "ZAXIRA: boshqa grafikda ishlayapti (savdo yo'q)");
   return INIT_SUCCEEDED;
  }

void OnDeinit(const int reason)
  {
   EventKillTimer();
   ReleaseLock();
   PanelDelete();
   for(int i = 0; i < ArraySize(g_sym); i++)
     {
      IndicatorRelease(g_hFast[i]);
      IndicatorRelease(g_hSlow[i]);
      IndicatorRelease(g_hRsi[i]);
      IndicatorRelease(g_hAdx[i]);
      IndicatorRelease(g_hAtr[i]);
     }
   Comment("");
  }

void OnTimer(void)
  {
   if(g_initError != "")
     {
      UpdatePanel(g_initError);                         // savdo yo'q, faqat xato paneli
      return;
     }
   bool master = AcquireLock();
   if(master != g_isMaster)
     {
      g_isMaster = master;
      if(master)
         PrintFormat("[MPP][LOCK] %s: bu nusxa ASOSIY bo'ldi - savdo qiladi", _Symbol);
      else
         PrintFormat("[MPP][LOCK] %s: ZAXIRA rejimiga o'tdi - boshqa nusxa ishlayapti", _Symbol);
     }
   if(!g_isMaster)
     {
      UpdatePanel("ZAXIRA: boshqa grafikda ishlayapti (savdo yo'q)");
      return;
     }

   ManageAll();

   if(IsFridayClose())
     {
      if(CountPositions() > 0)
         CloseAll("Juma - dam olish kunlari gap xavfi");
      UpdatePanel("Juma kechqurun - savdo yo'q");
      return;
     }

   //--- Kunlik foyda chegarasi: yetilsa ochiq pozitsiyalar yopiladi (yangi savdoni RiskGate to'xtatadi)
   if(InpCloseAtTarget && g_dailyUsd > 0.0 && CountPositions() > 0)
     {
      double dayClosed;
      int    dayStreak;
      DayStats(dayClosed, dayStreak);
      if(SR_TargetReached(dayClosed + FloatingProfit(), g_dailyUsd))
        {
         CloseAll("Kunlik foyda chegarasi");
         UpdatePanel("Kunlik chegara bajarildi - pozitsiyalar yopildi");
         return;                                    // tarix yangilanishi uchun shu sikl tugaydi
        }
     }

   string reason = "";
   bool ok = TradingGate(reason);
   UpdatePanel(reason);
   if(!ok)
      return;

   for(int i = 0; i < ArraySize(g_sym); i++)
      ScanSymbol(i);
  }

void OnTick(void)
  {
   // Hamma ish OnTimer da bajariladi (grafik simvoli tiklariga bog'liq emas)
  }

//+------------------------------------------------------------------+
//| Bitim to'liq yopilganda: TP3 / SL / BE / Juma yopish             |
//+------------------------------------------------------------------+
void OnTradeTransaction(const MqlTradeTransaction &trans,
                        const MqlTradeRequest &request,
                        const MqlTradeResult &result)
  {
   if(MQLInfoInteger(MQL_TESTER) || !InpUseAiGateway || !InpNotifyTradeEvents)
      return;
   if(!g_isMaster)
      return;                                       // zaxira nusxa Telegram xabarini takrorlamasin
   if(trans.type != TRADE_TRANSACTION_DEAL_ADD || trans.deal == 0)
      return;
   if(!HistoryDealSelect(trans.deal))
      return;
   if((ulong)HistoryDealGetInteger(trans.deal, DEAL_MAGIC) != g_magic)
      return;

   long entry = HistoryDealGetInteger(trans.deal, DEAL_ENTRY);
   if(entry != DEAL_ENTRY_OUT && entry != DEAL_ENTRY_OUT_BY)
      return;

   ulong posId = (ulong)HistoryDealGetInteger(trans.deal, DEAL_POSITION_ID);
   if(posId > 0 && PositionSelectByTicket(posId))
      return;                                       // qisman yopilish: pozitsiya hali ochiq

   string sym       = HistoryDealGetString(trans.deal, DEAL_SYMBOL);
   long   dealType  = HistoryDealGetInteger(trans.deal, DEAL_TYPE);
   string origDir   = (dealType == DEAL_TYPE_BUY) ? "SELL" : "BUY";
   double closePx   = HistoryDealGetDouble(trans.deal, DEAL_PRICE);
   double closedVol = HistoryDealGetDouble(trans.deal, DEAL_VOLUME);
   double dealPnL   = HistoryDealGetDouble(trans.deal, DEAL_PROFIT) + HistoryDealGetDouble(trans.deal, DEAL_SWAP) +
                      HistoryDealGetDouble(trans.deal, DEAL_COMMISSION);
   long   reason    = HistoryDealGetInteger(trans.deal, DEAL_REASON);

   // Kirish narxi va butun pozitsiya natijasi tarixdan olinadi
   double entryPx  = closePx;
   double totalPnL = 0.0;
   if(posId > 0 && HistorySelectByPosition(posId))
     {
      for(int j = 0; j < HistoryDealsTotal(); j++)
        {
         ulong d = HistoryDealGetTicket(j);
         if(d == 0)
            continue;
         if(HistoryDealGetInteger(d, DEAL_ENTRY) == DEAL_ENTRY_IN)
            entryPx = HistoryDealGetDouble(d, DEAL_PRICE);
         totalPnL += HistoryDealGetDouble(d, DEAL_PROFIT) + HistoryDealGetDouble(d, DEAL_SWAP) +
                     HistoryDealGetDouble(d, DEAL_COMMISSION);
        }
     }

   bool h1 = (GlobalVariableCheck(FlagKey(posId, "h1")) && GlobalVariableGet(FlagKey(posId, "h1")) > 0.5);
   string evType = "CLOSED";
   string note   = "Bitim yakunlandi";
   if(reason == DEAL_REASON_TP)
     {
      evType = "TP3_CLOSED";
      note   = "Yakuniy TP maqsadga yetdi!";
     }
   else if(reason == DEAL_REASON_SL)
     {
      if(h1 || totalPnL >= 0.0)
         note = "Breakeven / Trailing himoyasida yopildi";
      else
        {
         evType = "SL_HIT";
         note   = "Stop Loss darajasida yopildi";
        }
     }
   else
      note = "EA tomonidan yopildi (Juma / kunlik chegara / qo'lda)";
   note += StringFormat(" | Jami natija: %.2f$", totalPnL);

   NotifyEvent(sym, evType, origDir, posId, entryPx, closePx, 0.0, closedVol, 0.0, dealPnL, note);
   if(posId > 0)
      DeleteFlags(posId);
  }
//+------------------------------------------------------------------+
