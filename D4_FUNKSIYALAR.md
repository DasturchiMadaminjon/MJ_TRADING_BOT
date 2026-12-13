# D4 — zipdagi fayllar va funksiyalar ro'yxati

Bu fayl AST dan avtomatik yasalgan (qo'lda yozilmagan, shuning uchun eskirmaydi). **Qalin** = D4 da qo'shilgan funksiya/klass;
oddiy = oldingi to'lqinlardan (kitob_D, D2 yoki D3) mavjud. Faqat `.py` fayllar; hujjat va shablon fayllari: `PATCH_NOTES.md`.

## `bot.py` — o'zgargan (D4)
`GeminiBot (klass)`, `GeminiBot.__init__`, `GeminiBot._get_kb_files`, `GeminiBot._default_chat_id`, `async GeminiBot._handle_ai`, `async GeminiBot._ai_loop`, `async GeminiBot._process_pending_signals`, `async GeminiBot._market_loop`, `async GeminiBot._scan_symbol`, `async GeminiBot._scan_all`, `GeminiBot._signal_cooldown_window`, `GeminiBot._utcnow`, `GeminiBot._today_rows`, `async GeminiBot._open_exposure_list`, `async GeminiBot._notify_daily_lock`, `async GeminiBot._notify_psychology`, `GeminiBot._chase_distance`, `async GeminiBot._psychology_gate`, `async GeminiBot._book_gates`, `GeminiBot._tag_reason`, `GeminiBot._book_context`, `async GeminiBot._session_reminder_tick`, `async GeminiBot._session_reminder_loop`, `async GeminiBot._news_blocks`, `async GeminiBot._notify_ai_error`, `async GeminiBot._review_signal`, **`GeminiBot._dashboard_chart`**, `async GeminiBot._publish_analysis`, **`GeminiBot._write_analysis_state`**, **`GeminiBot._sanitize_sym`**, **`GeminiBot._update_symbol_dashboard`**, **`GeminiBot._store_ai_result`**, `async GeminiBot._refresh_dashboard_state`, `async GeminiBot._dashboard_state_loop`, `GeminiBot._shadow_record`, `GeminiBot._on_mt5_fill`, `GeminiBot._wire_shadow_hooks`, `async GeminiBot._shadow_outcome_tick`, `async GeminiBot._shadow_loop`, `GeminiBot._apply_evolution`, `async GeminiBot._news_loop`, `async GeminiBot._monitor_loop`, `async GeminiBot._process_webhook_item`, `async GeminiBot._handle_webhook_batch`, `async GeminiBot._webhook_loop`, `async GeminiBot._heartbeat_loop`, `async GeminiBot._alert_hit`, `async GeminiBot._check_price_alerts`, `async GeminiBot._price_alert_loop`, `async GeminiBot.run`

D4 da tanasi o'zgartirilgan mavjud funksiyalar: `GeminiBot._book_context`, `GeminiBot._handle_ai`, `GeminiBot._publish_analysis`, `GeminiBot._review_signal`, `GeminiBot._tag_reason`

## `core/indicator.py` — o'zgargan (D4)
`Signal (klass)`, `GeminiIndicator (klass)`, `GeminiIndicator.__init__`, `GeminiIndicator._float`, `GeminiIndicator._mults`, `GeminiIndicator._mode_text`, `GeminiIndicator._sweeps_enabled`, `GeminiIndicator._pullback_enabled`, `GeminiIndicator._fibo_engulfing_enabled`, `GeminiIndicator._targets`, `GeminiIndicator._asian_flags`, `GeminiIndicator._session_bonus`, `GeminiIndicator._get_swings`, `GeminiIndicator._get_trend`, `GeminiIndicator._detect_structure_break`, `GeminiIndicator._get_fibo_zone`, `GeminiIndicator._find_unmitigated_fvg`, `GeminiIndicator._get_atr_buffer`, `GeminiIndicator.draw_chart_bytes`, `GeminiIndicator._poi`, `GeminiIndicator._alignment`, `GeminiIndicator._quality`, `GeminiIndicator._poi_tags`, `GeminiIndicator._quality_book`, `GeminiIndicator._book_setups`, `GeminiIndicator._signal_from_setup`, `GeminiIndicator.generate_signal`

D4 da tanasi o'zgartirilgan mavjud funksiyalar: `GeminiIndicator.draw_chart_bytes`

## `scripts/profit_probability.py` — D3 dan o'zgarmagan
`_number`, `build_parser`, `main`

## `scripts/risk_guard_settings.py` — faqat modul darajasi o'zgargan: konstanta, import yoki hujjat qatori (D4)
(funksiya yo'q: yaxlit skript)

## `scripts/weekly_report.py` — o'zgargan (D4)
`_positive_int`, `_utc_time`, `build_parser`, **`_jsonl_report`**, `main`

D4 da tanasi o'zgartirilgan mavjud funksiyalar: `build_parser`, `main`

## `tests/test_d3_v275_port.py` — D3 dan o'zgarmagan
161 ta test funksiyasi; klasslar: `FiboPatternTests (klass)`, `SessionInfoTests (klass)`, `AsianSweepTests (klass)`, `CheckPsychologyTests (klass)`, `ChasingAtrTests (klass)`, `LossStreakTests (klass)`, `DailyTradeCountTests (klass)`, `PsychologySettingsTests (klass)`, `PsychologyVerdictTests (klass)`, `TargetsTests (klass)`, `IndicatorWiringTests (klass)`, `WeekBudgetTests (klass)`, `WeekBudgetMT5Tests (klass)`, `PsychologyGateTests (klass)`, `BasicFormulaTests (klass)`, `ProbProfitTests (klass)`, `BootstrapTests (klass)`, `SimulationTests (klass)`, `AssessTests (klass)`, `ScenarioTableTests (klass)`, `JournalValuesTests (klass)`, `ProfitProbabilityScriptTests (klass)`, `TestSMCBooksCompliance (klass)`

## `tests/test_d4_1_session_tag.py` — YANGI fayl (D4)
9 ta test funksiyasi; klasslar: **`Sig (klass)`**, **`FrozenSig (klass)`**, **`SessionTagTests (klass)`**, **`BookContextSessionLabelTests (klass)`**

## `tests/test_d4_v276_port.py` — YANGI fayl (D4)
97 ta test funksiyasi; klasslar: **`MemDB (klass)`**, **`WeeklyLossCheckContractTests (klass)`**, **`TotalDrawdownCheckContractTests (klass)`**, **`StatusFunctionsKeepTheD2LogicTests (klass)`**, **`MaxPosAliasTests (klass)`**, **`ShadowJsonlTests (klass)`**, **`WeeklyReportLegacyOptionsTests (klass)`**, **`KillSwitchNotifierTests (klass)`**, **`RiskFacade (klass)`**, **`V276TelegramCase (klass)`**, **`TelegramLimitButtonsTests (klass)`**, **`TelegramRiskStatusTests (klass)`**, **`TelegramKillSwitchNotifierTests (klass)`**, **`ChartRouteTests (klass)`**, **`BotDashboardCompatTests (klass)`**, **`BotAiRequestFeedsTheCardTests (klass)`**, **`IndicatorWithoutMplfinanceTests (klass)`**

## `tests/test_mt5_spread_check.py` — D3 dan o'zgarmagan
5 ta test funksiyasi; klasslar: `FakeDB (klass)`, `FakeMT5 (klass)`

## `tests/test_multi_account_trades.py` — D3 dan o'zgarmagan
32 ta test funksiyasi; klasslar: `FakeMT5 (klass)`, `TempDbCase (klass)`, `TradeLoginStorageTests (klass)`, `TradeTableMigrationTests (klass)`, `MultiAccountCase (klass)`, `MonitorPerAccountTests (klass)`, `ManagerTwoAccountsTests (klass)`

## `tests/test_risk_settings.py` — D3 dan o'zgarmagan
10 ta test funksiyasi; klasslar: `DictDB (klass)`

## `tests/test_smc_books_compliance.py` — YANGI fayl (D4)
5 ta test funksiyasi; klasslar: **`TestSMCBooksCompliance (klass)`**

## `tests/test_word_plan_compliance.py` — o'zgargan (D4)
219 ta test funksiyasi; klasslar: `TempDirCase (klass)`, `DictDB (klass)`, `FakeMT5 (klass)`, `MT5Case (klass)`, `PositionLimitSettingTests (klass)`, `DuplicateGuardTests (klass)`, `FakeMt5Facade (klass)`, `FakeSession (klass)`, `TelegramCase (klass)`, `TelegramPositionLimitTests (klass)`, `WeekStartTests (klass)`, **`WeeklyLossStatusTests (klass)`**, **`TotalDrawdownStatusTests (klass)`**, `FrozenClockMixin (klass)`, `WeeklyBase (klass)`, `WeeklyKillSwitchTests (klass)`, `TotalKillSwitchTests (klass)`, `KillSwitchResetTests (klass)`, `TelegramKillSwitchAlertTests (klass)`, `ShadowCase (klass)`, `ShadowRecordingTests (klass)`, `ComputeRTests (klass)`, `PipAndSlippageTests (klass)`, `ShadowSettleTests (klass)`, `ShadowStatisticsTests (klass)`, `ShadowReportTests (klass)`, `WeeklyReportScriptTests (klass)`, `MT5OnFillHookTests (klass)`, `BotSig (klass)`, `BotCase (klass)`, `BotShadowRecordingTests (klass)`, `BotShadowOutcomeTests (klass)`, `BotShadowFillHookTests (klass)`, `SanitizeSymbolTests (klass)`, `SaveChartTests (klass)`, `FiboZoneTests (klass)`, `SmcSummaryTests (klass)`, `RiskSnapshotTests (klass)`, `DashboardSummaryTests (klass)`, `BotAnalysisPublishTests (klass)`, `BotDashboardStateTests (klass)`, `DashboardCase (klass)`, `DashboardLoginTests (klass)`, `DashboardApiTests (klass)`, `DashboardActionTests (klass)`, `DashboardStaticProtectionTests (klass)`, `IndexTemplateTests (klass)`, `BotDashboardRequestTests (klass)`, **`_MemDB (klass)`**, **`TestWordPlanCompliance (klass)`**

## `utils/chart_store.py` — faqat modul darajasi o'zgargan: konstanta, import yoki hujjat qatori (D4)
`charts_dir`, `sanitize_symbol`, `chart_filename`, `is_chart_url`, `save_chart`, `clean_text`, `_num`, `fibo_zone`, `build_smc_summary`

## `utils/dashboard.py` — o'zgargan (D4)
`_finite`, `_public_summary`, `_public_symbol`, `_FailureLimiter (klass)`, `_FailureLimiter.__init__`, `_FailureLimiter._recent`, `_FailureLimiter.blocked`, `_FailureLimiter.record`, `_FailureLimiter.reset`, `_dashboard_password`, `create_app`

D4 da tanasi o'zgartirilgan mavjud funksiyalar: `_public_symbol`, `create_app`

## `utils/database.py` — D3 dan o'zgarmagan
`DatabaseManager (klass)`, `DatabaseManager.__init__`, `DatabaseManager._get_conn`, `DatabaseManager._execute_query`, `DatabaseManager._init_db`, `DatabaseManager._migrate_mt5_trades_login`, `DatabaseManager._login_from`, `DatabaseManager._trade_login`, `DatabaseManager.add_mt5_trade`, `DatabaseManager.get_active_mt5_trades`, `DatabaseManager.mark_mt5_tp1_done`, `DatabaseManager.delete_mt5_trade`, `DatabaseManager.add_signal`, `DatabaseManager.get_pending_signals`, `DatabaseManager._result_class`, `DatabaseManager._r_multiple`, `DatabaseManager._result_r`, `DatabaseManager.update_signal_result`, `DatabaseManager.mark_signal_result`, `DatabaseManager.get_today_signals`, `DatabaseManager.delete_settings_by_prefix`, `DatabaseManager.get_signal_journal`, `DatabaseManager.get_period_pnl`, `DatabaseManager.add_history`, `DatabaseManager.get_history`, `DatabaseManager.add_chat_message`, `DatabaseManager.get_chat_history`, `DatabaseManager.set_setting`, `DatabaseManager.get_setting`, `DatabaseManager.register_or_update_user`, `DatabaseManager.get_user_status`, `DatabaseManager.update_user_status`, `DatabaseManager.get_all_users`, `DatabaseManager.get_stats`, `DatabaseManager.clear_all_stats`, `DatabaseManager.has_active_subscription`, `DatabaseManager.activate_subscription`, `DatabaseManager.create_sub_payment`, `DatabaseManager.get_sub_payment`, `DatabaseManager.update_sub_payment_status`, `DatabaseManager.delete_user`, `DatabaseManager.delete_all_users`

## `utils/mt5_client.py` — o'zgargan (D4)
`_synchronized`, `MT5Client (klass)`, `MT5Client.__init__`, `MT5Client._init_accounts_table`, `MT5Client.is_available`, `MT5Client._saved_creds`, `MT5Client.connect`, `MT5Client.ensure_connected`, `MT5Client.disconnect`, `MT5Client.get_account_info`, `MT5Client.resolve_symbol`, `MT5Client.check_spread_ex`, `MT5Client.check_spread`, `MT5Client.check_daily_drawdown`, `MT5Client.drain_alerts`, `MT5Client._alert_once`, **`MT5Client.set_kill_switch_notifier`**, **`MT5Client._emit_alert`**, **`MT5Client._notify_kill_switch`**, `MT5Client._kill_alert`, `MT5Client.risk_snapshot`, `MT5Client.check_weekly_drawdown`, `MT5Client.check_total_drawdown`, `MT5Client._tick_params`, `MT5Client.calculate_lot_ex`, `MT5Client.calculate_lot`, `MT5Client._filling_mode`, `MT5Client._position_items`, `MT5Client.open_trade`, `MT5Client.get_open_positions`, `MT5Client.close_position`, `MT5Client.modify_sl_tp`, `MT5Client.move_to_breakeven`, `MT5Client.panic_close_all`, `MT5Client.connected_login`, `MT5Client.process_breakeven_and_partial`, `MT5Client.get_positions_by_magic`, `MT5Client.close_positions_by_magic`, `MT5Client.get_deals_summary_by_magic`, `MT5Client.list_accounts`, `MT5Client.get_account_record`, `MT5Client.get_active_account_record`, `MT5Client.add_or_update_account`, `MT5Client.delete_account`, `MT5Client.toggle_auto_copy`, `MT5Client.set_terminal_path`, `MT5Client.connect_account`, `MT5Client.restore_active_account`, `MT5Client.get_account_analytics`, `MT5Client.get_all_accounts_summary`, `MT5Client.duplicate_position_note`, `MT5Client.account_session`, `MT5Client._open_checked`, `MT5Client.open_trade_all_accounts`

D4 da tanasi o'zgartirilgan mavjud funksiyalar: `MT5Client.__init__`, `MT5Client._alert_once`, `MT5Client.check_total_drawdown`, `MT5Client.check_weekly_drawdown`

## `utils/outcome.py` — D3 dan o'zgarmagan
`_utc_index`, `bars_since`, `evaluate_outcome`, `resolve_exit`, `bars_needed`

## `utils/profit_probability.py` — D3 dan o'zgarmagan
`_finite`, `_positive`, `_clean`, `breakeven_win_rate`, `expectancy_r`, `wilson_interval`, `prob_profit`, `bootstrap_summary`, `simulate_equity`, `_level`, `_mean`, `assess`, `_pct`, `format_text`, `scenario_table`, `format_scenario_text`

## `utils/psychology_guard.py` — D3 dan o'zgarmagan
`check_trading_psychology`, `_finite`, `chasing_atr`, `_parse_time`, `_closed_rows`, `loss_streak_from_rows`, `daily_trade_count`, `_count`, `_positive_float`, `psychology_settings`, `psychology_verdict`

## `utils/risk_guard.py` — o'zgargan (D4)
`parse_pct`, `position_risk_usd`, `open_risk_total`, `total_risk_check`, `day_budget_check`, `week_budget_check`, `week_start_utc`, `_finite`, **`weekly_loss_status`**, **`total_drawdown_status`**, `weekly_loss_check`, `total_drawdown_check`

D4 da tanasi o'zgartirilgan mavjud funksiyalar: `total_drawdown_check`, `weekly_loss_check`

## `utils/risk_settings.py` — o'zgargan (D4)
`reset_kill_switch`, `get_all`, `_parse`, `set_value`, `render`, `main`

D4 da tanasi o'zgartirilgan mavjud funksiyalar: `set_value`

## `utils/shadow_journal.py` — faqat modul darajasi o'zgargan: konstanta, import yoki hujjat qatori (D4)
`_utc`, `_fmt`, `_parse`, `_finite`, `_direction`, `symbol_key`, `_symbols_match`, `pip_size`, `compute_r`, `compute_stats`, `ShadowJournal (klass)`, `ShadowJournal.__init__`, `ShadowJournal._connect`, `ShadowJournal._query`, `ShadowJournal._execute`, `ShadowJournal.record_signal`, `ShadowJournal.record_fill`, `ShadowJournal._finish`, `ShadowJournal.settle`, `ShadowJournal.close_signal`, `ShadowJournal.get`, `ShadowJournal.open_signals`, `ShadowJournal.recent`, `ShadowJournal._window`, `ShadowJournal.report`, `ShadowJournal.closed_r_values`, `dashboard_summary`, `_safe_text`, `report_csv_rows`, `write_report_csv`, `format_report_text`

## `utils/shadow_jsonl.py` — YANGI fayl (D4)
**`_finite`**, **`_required_price`**, **`_optional_price`**, **`compute_r_multiple`**, **`_normalize_verdict`**, **`record_signal`**, **`_read_entries`**, **`load_entries`**, **`_rewrite_entries`**, **`_normalize_status`**, **`update_entry_outcome`**, **`_closed_r_values`**, **`summarize_group`**, **`summarize_journal`**, **`_csv_safe`**, **`export_weekly_csv`**

## `utils/smc_fibo_patterns.py` — D3 dan o'zgarmagan
`_body`, `detect_engulfing`, `detect_order_blocks`, `calc_fibo_engulfing_levels`

## `utils/smc_sessions.py` — D3 dan o'zgarmagan
`_as_utc`, `get_session_info`, `current_session`, `_no_sweep`, `detect_asian_sweep`, `_utc_index`, `detect_asian_range_sweep`

## `utils/telegram.py` — o'zgargan (D4)
`TelegramNotifier (klass)`, `TelegramNotifier.__init__`, `async TelegramNotifier.get_ai_analysis`, `async TelegramNotifier.get_session`, `async TelegramNotifier._mt5_monitor_loop`, `async TelegramNotifier._flush_risk_alerts`, **`TelegramNotifier._sync_kill_switch_alert`**, `TelegramNotifier._redact`, `TelegramNotifier._retry_after`, `async TelegramNotifier.send`, `TelegramNotifier.get_active_user_ids`, `async TelegramNotifier.send_action`, `async TelegramNotifier.send_photo`, `async TelegramNotifier.poll_updates`, `TelegramNotifier._settings_kb`, `TelegramNotifier._pos_limit_value`, `TelegramNotifier.pos_limit_label`, `TelegramNotifier.pos_limit_keyboard`, **`TelegramNotifier.pct_limit_keyboard`**, **`TelegramNotifier._risk_limit_confirmation`**, `async TelegramNotifier._send_mt5_menu`, `async TelegramNotifier._send_open_positions`, `async TelegramNotifier._send_account_dashboard`, `async TelegramNotifier._send_account_positions`, `async TelegramNotifier._send_account_pro_stats`, `async TelegramNotifier._send_full_status`, `async TelegramNotifier._send_robots_menu`, `async TelegramNotifier._send_users_list`, `TelegramNotifier._load_sub_plans_list`, `TelegramNotifier._save_sub_plans_list`, `TelegramNotifier._get_sub_plans`, `async TelegramNotifier._send_sub_admin_settings`, `TelegramNotifier._sub_contact_row`, `async TelegramNotifier._send_subscription_menu`, `async TelegramNotifier._send_photo_by_id`, `async TelegramNotifier.handle_update`

D4 da tanasi o'zgartirilgan mavjud funksiyalar: `TelegramNotifier.__init__`, `TelegramNotifier._send_mt5_menu`, `TelegramNotifier.handle_update`

**D4 da qo'shilgan funksiya/klass/metod soni (testlardan tashqari):** 30
