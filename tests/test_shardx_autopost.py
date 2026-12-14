"""Kiểm thử bộ đọc tài khoản, proxy tĩnh, khoảng chờ ngẫu nhiên, pipeline và nhân ShardX."""

from __future__ import annotations

from datetime import datetime
import importlib
from io import BytesIO
import json
from pathlib import Path
import random
import re
import tempfile
import threading
import unittest

from unittest.mock import Mock, patch

import openpyxl
from PIL import Image, ImageDraw

from autopost.accounts_reader import (
    AutopostTracker,
    REPORT_HEADERS,
    TRACKER_HEADERS,
    parse_accounts_text,
    read_accounts_from_excel,
    strip_leading_row_number,
)
from autopost.browser import mumu_engine, proxy_relay
from autopost.browser.mumu_engine import (
    MuMuController,
    MuMuDeviceSession,
    MuMuEngineError,
    extract_android_profile_stats,
    find_node,
    parse_ui_nodes,
    random_device_spec,
    random_hardware_profile,
)
from autopost.browser.proxy_relay import (
    LocalProxyRelay,
    ProxyConfig,
    parse_proxies_text,
    parse_proxy_line,
)
from scripts.context import (
    ActionContext,
    AutopostStepError,
    MuMuBlankScreenError,
    generate_vietnamese_name,
    parse_tiktok_count,
    pick_random_avatar,
    pick_random_bio,
    pick_random_videos_in_folder,
    wait_between_actions,
    wait_human_delay,
)
from scripts.pipeline import ACTION_MODULES, run_account_pipeline

USER_SAMPLE_ROW = (
    "2026-11-23 02:30:34\tdemo02@example.test\tDemoPass04@123\t@demo_handle_02\t"
    "https://www.tiktok.com/@demo_handle_02\t09/05/2005\tIP: 192.0.2.10 (MuMu #0)\t"
    "MuMu #0 (Android Device)\tThành công\tMới tạo (Live)\t2026-11-23 03:28:24\t"
    "Hoàn tất đăng ký trên MuMu #0 (Android Device) | OTP: 123456 | Username: @demo_handle_02 | "
    "Đã đóng app, xóa cache/cookie Chrome & tắt MuMu\t"
    "2. Demo02@example.test|DemoPass04|M.C547_BAY.0.U.MsaArtifacts.TEST_REFRESH_TOKEN_01|00000000-0000-4000-8000-000000000001\t"
    "[03:28:24] ✅ Hoàn tất đăng ký, đã đăng nhập\tĐã đăng ký xong (không cần dùng lại)"
)


class ShardXAutopostTests(unittest.TestCase):
    def test_parse_exact_user_sample_row_and_filter_failed_rows(self):
        failed_row = (
            "2026-11-23 02:35:00\tdemo04@example.test\tabc@123\t\t\t01/01/2000\t\t\t"
            "Đăng ký lỗi\tĐăng ký lỗi\t\tLỗi CAPTCHA\t1. demo04@example.test|abc|tok|cid\t\t"
        )
        dead_row = (
            "2026-11-23 02:40:00\tdemo06@example.test\tabc@123\t@deaduser\t\t01/01/2000\t\t\t"
            "Thành công\tĐã Die\t\tKênh khóa\t3. demo06@example.test|abc|tok|cid\t\t"
        )
        header_row = "Thời gian tạo\tEmail\tMật khẩu TikTok\tUsername\tLink kênh"
        text = "\n".join([header_row, USER_SAMPLE_ROW, failed_row, dead_row])

        valid, skipped = parse_accounts_text(text)
        self.assertEqual(len(valid), 1)
        self.assertEqual(len(skipped), 2)

        acc = valid[0]
        self.assertEqual(acc.email, "demo02@example.test")
        self.assertEqual(acc.password, "DemoPass04@123")
        self.assertEqual(acc.clean_handle, "@demo_handle_02")
        self.assertEqual(acc.profile_url, "https://www.tiktok.com/@demo_handle_02")
        # Phải bỏ số thứ tự '2. ' ở đầu nhưng giữ nguyên chữ hoa/thường gốc của OAuth token!
        self.assertTrue(acc.clean_oauth_line.startswith("Demo02@example.test|DemoPass04|M.C547_BAY."))
        self.assertTrue(acc.clean_oauth_line.endswith("|00000000-0000-4000-8000-000000000001"))
        self.assertEqual(strip_leading_row_number("demo07@example.test|pw"), "demo07@example.test|pw")

    def test_all_8_script_modules_import_cleanly(self):
        self.assertEqual(len(ACTION_MODULES), 8)
        for mod_name in ACTION_MODULES:
            mod = importlib.import_module(f"scripts.{mod_name}")
            self.assertEqual(getattr(mod, "ACTION_NAME"), mod_name)
            self.assertTrue(callable(getattr(mod, "run")))

    def test_otp_extraction_and_schedule_slots(self):
        otp_mod = importlib.import_module("scripts.03_lay_ma_otp_hotmail")
        sched_mod = importlib.import_module("scripts.07_len_lich_dang_bai")

        html_sample = "Color #123456 - Your TikTok verification code is 766796. Valid for 10 minutes."
        self.assertEqual(otp_mod.extract_six_digit_code(html_sample), "766796")

        now = datetime(2026, 11, 25, 9, 32, 15)
        slots = sched_mod.compute_schedule_slots(
            4,
            start_time=None,
            min_interval_minutes=25,
            max_interval_minutes=35,
            now=now,
        )
        self.assertEqual(len(slots), 4)
        for idx, slot in enumerate(slots):
            self.assertEqual(slot.minute % 5, 0)
            self.assertGreaterEqual(slot, datetime(2026, 11, 25, 10, 0, 0))
            if idx > 0:
                self.assertGreater(slot, slots[idx - 1])

    def test_proxy_parsing_and_local_relay_lifecycle(self):
        raw = """
        # Static proxies
        192.0.2.11:8080
        192.0.2.12:8080:myuser:myp@ss
        socks5://u1:p1@192.0.2.13:1080
        """
        proxies = parse_proxies_text(raw)
        self.assertEqual(len(proxies), 3)
        self.assertFalse(proxies[0].requires_relay)
        self.assertTrue(proxies[1].requires_relay)
        self.assertEqual(proxies[2].scheme, "socks5")

        p_auth = parse_proxy_line("192.0.2.12:8080:myuser:myp@ss")
        with LocalProxyRelay(p_auth) as relay:
            self.assertIsNotNone(relay.port)
            self.assertTrue(relay.chrome_proxy_server.startswith("http://127.0.0.1:"))

    def test_vietnamese_name_bio_avatar_and_default_random_delays(self):
        recorded_sleeps: list[float] = []
        for _ in range(20):
            name = generate_vietnamese_name()
            self.assertTrue(3 <= len(name) <= 30)
            self.assertEqual(len(name.split()), 2)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            av_dir = tmp_path / "avatars"
            av_dir.mkdir()
            (av_dir / "a1.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
            chosen_av = pick_random_avatar(av_dir)
            self.assertIsNotNone(chosen_av)
            self.assertEqual(chosen_av.name, "a1.png")

            bio_file = tmp_path / "bios.txt"
            bio_file.write_text("Tiểu sử thử nghiệm tiếng Việt ✨\n", encoding="utf-8")
            self.assertEqual(pick_random_bio(bio_file), "Tiểu sử thử nghiệm tiếng Việt ✨")

            d1 = wait_human_delay(reason="Test thao tác", sleep_fn=recorded_sleeps.append)
            d2 = wait_between_actions(action_done="01", next_action="02", sleep_fn=recorded_sleeps.append)
            self.assertTrue(7.0 <= d1 <= 10.0)
            self.assertTrue(7.0 <= d2 <= 10.0)
            self.assertEqual(len(recorded_sleeps), 2)

            # Kiểm tra Tracker xuất & đọc lại Excel
            tracker = AutopostTracker(tmp_path)
            tracker.upsert(
                "demo02@example.test",
                username="@demo_handle_02",
                display_name="Nguyễn Thảo Vy",
                bio="Tiểu sử thử nghiệm",
                scheduled_count=3,
                status="Hoàn tất",
            )
            self.assertTrue(tracker.excel_path.is_file())

    def test_pipeline_orchestration_waits_between_every_step_and_cleans_up(self):
        valid, _ = parse_accounts_text(USER_SAMPLE_ROW)
        calls: list[str] = []
        sleeps: list[float] = []

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ctx = ActionContext(
                account=valid[0],
                data_dir=tmp_dir,
                profiles_root=tmp_dir / "profiles",
            )
            # Kiểm thử pipeline với chuỗi module giả lập nhỏ
            import sys
            import types

            fake_m1 = types.ModuleType("scripts._fake_01")
            fake_m1.ACTION_NAME = "_fake_01"
            fake_m1.run = lambda c: (calls.append("01"), c.human_pause("step1"))

            fake_m2 = types.ModuleType("scripts._fake_02")
            fake_m2.ACTION_NAME = "_fake_02"
            fake_m2.run = lambda c: (calls.append("02"), c.human_pause("step2"))

            fake_clean = types.ModuleType("scripts._fake_clean")
            fake_clean.ACTION_NAME = "_fake_clean"
            fake_clean.run = lambda c: calls.append("clean")

            sys.modules["scripts._fake_01"] = fake_m1
            sys.modules["scripts._fake_02"] = fake_m2
            sys.modules["scripts._fake_clean"] = fake_clean
            try:
                tracker = AutopostTracker(tmp_dir)
                run_account_pipeline(
                    ctx,
                    action_modules=("_fake_01", "_fake_02"),
                    cleanup_module="_fake_clean",
                    tracker=tracker,
                    sleep_fn=sleeps.append,
                )
            finally:
                for k in ("scripts._fake_01", "scripts._fake_02", "scripts._fake_clean"):
                    sys.modules.pop(k, None)

            self.assertEqual(calls, ["01", "02", "clean"])
            # Hai lần chờ thao tác và hai lần chờ chuyển bước.
            self.assertEqual(len(sleeps), 4)
            for s in sleeps:
                self.assertTrue(7.0 <= s <= 10.0)

    def test_csv_with_quoted_commas_and_cloned_excel_file(self):
        csv_sample = "\n".join(
            [
                "Thời gian tạo,Email,Mật khẩu TikTok,Username,Link kênh,Ngày sinh,Proxy,Profile ID,Kết quả đăng ký,Trạng thái sống/chết,Lần kiểm tra cuối,Ghi chú,Dòng reg.txt (đầy đủ),Giai đoạn / Log cuối,Dùng lại được?",
                '2026-11-20 13:54:16,demo08@example.test,DemoPass01@123,@demo_handle_01,https://www.tiktok.com/@demo_handle_01,06/03/1993,http://192.0.2.14:10636 | VNPT | LangSon1,demo-profile-01,Thành công,Mới tạo (Live),2026-11-20 14:05:48,"Đăng ký hoàn tất, đã xác nhận đăng nhập.",1. Demo08@example.test|DemoPass01|M.C515_BAY.0.U.MsaArtifacts.TEST_REFRESH_TOKEN_02|00000000-0000-4000-8000-000000000001,"[14:05:48] ✅ Hoàn tất đăng ký, đã đăng nhập",Đã đăng ký xong (không cần dùng lại)',
                '2026-11-24 11:09:50,demo09@example.test,DemoPass03@123,,,16/10/2001,http://192.0.2.15:43437 (auth),MuMu #2,Thành công,Mới tạo (Live),2026-11-24 11:14:13,Lỗi tạo Username,Demo09@example.test|DemoPass03|M.C547_BAY.0.U.MsaArtifacts.TEST_REFRESH_TOKEN_03|00000000-0000-4000-8000-000000000001,"[11:14:13] ✅ Hoàn tất đăng ký, đã đăng nhập",Đã đăng ký xong (không cần dùng lại)',
                '2026-11-24 12:43:15,demo10@example.test,DemoPass02@123,,,,,Template #0,Thất bại,Đăng ký lỗi,2026-11-24 12:45:21,Lỗi chrome,Demo10@example.test|DemoPass02|M.C546_BAY.0.U.MsaArtifacts.TEST_REFRESH_TOKEN_04|00000000-0000-4000-8000-000000000001,[12:45:21] ❌ Không mở/kết nối được Chrome,Có - dùng lại được',
            ]
        )
        valid, skipped = parse_accounts_text(csv_sample)
        self.assertEqual(len(valid), 2)
        self.assertEqual(len(skipped), 1)
        self.assertEqual(valid[0].email, "demo08@example.test")
        self.assertEqual(
            valid[0].clean_oauth_line,
            "Demo08@example.test|DemoPass01|M.C515_BAY.0.U.MsaArtifacts.TEST_REFRESH_TOKEN_02|00000000-0000-4000-8000-000000000001",
        )
        self.assertEqual(valid[1].email, "demo09@example.test")
        self.assertEqual(valid[1].clean_handle, "")
        self.assertEqual(valid[1].profile_url, "https://www.tiktok.com/")

        cloned_xlsx = Path("input_accounts/accounts_tracker.xlsx")
        if cloned_xlsx.is_file():
            xlsx_valid, xlsx_skipped = read_accounts_from_excel(cloned_xlsx)
            self.assertGreater(len(xlsx_valid), 0)
            for item in xlsx_valid:
                self.assertIn("@", item.email)
                self.assertTrue(len(item.password) > 0)
                self.assertIn("|", item.clean_oauth_line)
                self.assertFalse(item.clean_oauth_line[0].isdigit() and item.clean_oauth_line[1:3] == ". ")

    def test_no_tunproxy_or_proxifier_symbols(self):
        for forbidden in (
            "TUNPROXY_APK_NAME",
            "TUNPROXY_PACKAGE",
            "DEFAULT_TUNPROXY_APK",
            "find_tunproxy_apk",
        ):
            self.assertFalse(hasattr(mumu_engine, forbidden), f"Unexpected TunProxy symbol: {forbidden}")
        self.assertFalse(
            hasattr(MuMuController, "_setup_tunproxy_vpn"),
            "Unexpected TunProxy method on MuMuController: _setup_tunproxy_vpn",
        )
        for forbidden_proxy_sym in (
            "ProxifierRelaySession",
            "build_proxifier_mumu_profile_xml",
            "find_proxifier_exe",
            "FAKEPROXY_DEFAULT_EXE",
        ):
            self.assertFalse(
                hasattr(proxy_relay, forbidden_proxy_sym),
                f"Unexpected Proxifier/FakeProxy symbol: {forbidden_proxy_sym}",
            )

    def test_mumu_attach_and_detach_local_relay_proxy_via_adb_reverse(self):
        ctrl = object.__new__(MuMuController)
        adb_calls = []

        class FakeRelay:
            def __init__(self):
                self.connection_count = 0

        fake_relay = FakeRelay()

        class FakeProc:
            def __init__(self, returncode=0, stdout="", stderr=""):
                self.returncode = returncode
                self.stdout = stdout
                self.stderr = stderr

        def fake_adb(serial, *args, timeout=120):
            adb_calls.append((serial, args))
            if len(args) >= 2 and args[0] == "shell" and args[1] == "curl":
                fake_relay.connection_count += 1
                return FakeProc(0, stdout="192.0.2.16\n")
            return FakeProc(0, stdout="OK\n")

        ctrl._adb = fake_adb
        proxy = parse_proxy_line("192.0.2.16:43696:u:p")
        exit_ip = ctrl.attach_local_relay_proxy(
            "127.0.0.1:16416",
            62895,
            proxy,
            verify_ip=True,
            relay=fake_relay,
        )
        self.assertEqual(exit_ip, "192.0.2.16")
        self.assertIn(("127.0.0.1:16416", ("reverse", "tcp:62895", "tcp:62895")), adb_calls)
        self.assertIn(
            ("127.0.0.1:16416", ("shell", "settings", "put", "global", "http_proxy", "127.0.0.1:62895")),
            adb_calls,
        )
        self.assertIn(
            ("127.0.0.1:16416", ("shell", "setprop", "persist.sys.timezone", "Asia/Ho_Chi_Minh")),
            adb_calls,
        )
        self.assertIn(
            (
                "127.0.0.1:16416",
                ("shell", "curl", "-s", "--max-time", "12", "-x", "http://127.0.0.1:62895", "https://api.ipify.org"),
            ),
            adb_calls,
        )

        # Nếu traffic không đi qua LocalProxyRelay (connection_count không tăng), phải báo lỗi để chống lộ IP thật
        stale_relay = FakeRelay()

        def fake_adb_no_relay(serial, *args, timeout=120):
            if len(args) >= 2 and args[0] == "shell" and args[1] == "curl":
                return FakeProc(0, stdout="192.0.2.17\n")
            return FakeProc(0, stdout="OK\n")

        ctrl._adb = fake_adb_no_relay
        with self.assertRaises(MuMuEngineError):
            ctrl.attach_local_relay_proxy(
                "127.0.0.1:16416",
                62895,
                proxy,
                verify_ip=True,
                relay=stale_relay,
            )

        adb_calls.clear()
        ctrl._adb = fake_adb
        ctrl.detach_local_relay_proxy("127.0.0.1:16416", relay_port=62895)
        self.assertIn(
            ("127.0.0.1:16416", ("shell", "settings", "put", "global", "http_proxy", ":0")),
            adb_calls,
        )
        self.assertIn(("127.0.0.1:16416", ("reverse", "--remove", "tcp:62895")), adb_calls)

    def test_mumu_disables_play_store_and_checks_result(self):
        controller = object.__new__(MuMuController)
        package = "com.android.vending"
        enabled = Mock(returncode=0, stdout=f"package:{package}\n")
        disabled = Mock(returncode=0, stdout="")

        for states, expected, calls in (
            ([enabled, disabled, disabled], True, 3),
            ([disabled], False, 1),
            ([enabled, disabled, enabled], None, 3),
        ):
            with self.subTest(expected=expected):
                controller._adb = Mock(side_effect=states)
                if expected is None:
                    with self.assertRaisesRegex(MuMuEngineError, "Không xác nhận"):
                        controller.disable_play_store_updates("vm")
                else:
                    self.assertIs(controller.disable_play_store_updates("vm"), expected)
                self.assertEqual(controller._adb.call_count, calls)
                if calls == 3:
                    self.assertEqual(
                        controller._adb.call_args_list[1].args,
                        ("vm", "shell", "pm", "disable-user", "--user", "0", package),
                    )

    def test_step03_external_chrome_launches_without_proxy(self):
        otp_mod = importlib.import_module("scripts.03_lay_ma_otp_hotmail")
        launch_calls = []
        context_calls = []

        fake_button = Mock()
        fake_button.count.return_value = 1
        fake_button.is_visible.return_value = True
        fake_button.is_enabled.return_value = True

        fake_box = Mock()
        fake_box.first = fake_box
        fake_box.count.return_value = 1
        fake_box.is_visible.return_value = True

        fake_card = Mock()
        fake_card.inner_text.return_value = "TikTok verification code is 654321. 07/12/2026 15:00:00"

        fake_cards = Mock()
        fake_cards.count.return_value = 1
        fake_cards.first = fake_card

        fake_result_box = Mock()
        fake_result_box.first = fake_result_box
        fake_result_box.count.return_value = 1
        fake_result_box.is_visible.return_value = True
        fake_result_box.locator.return_value = fake_cards
        fake_cards.filter.return_value = fake_cards

        fake_page = Mock()
        fake_page.get_by_role.return_value.first = fake_button
        fake_page.locator.side_effect = lambda sel: fake_box if sel == "textarea" else fake_result_box

        fake_context = Mock()
        fake_context.new_page.return_value = fake_page

        fake_browser = Mock()
        def record_new_context(**kwargs):
            context_calls.append(kwargs)
            return fake_context
        fake_browser.new_context.side_effect = record_new_context

        fake_pw = Mock()
        def record_launch(**kwargs):
            launch_calls.append(kwargs)
            return fake_browser
        fake_pw.chromium.launch.side_effect = record_launch

        fake_cm = Mock()
        fake_cm.__enter__ = Mock(return_value=fake_pw)
        fake_cm.__exit__ = Mock(return_value=False)

        with patch("playwright.sync_api.sync_playwright", return_value=fake_cm):
            code = otp_mod.fetch_otp_from_socialautopro_v2(
                "demo11@example.test|pw|tok|cid",
                action_delay_range=(0.0, 0.0),
                wait_after_read_seconds=0.0,
                max_wait_seconds=2.0,
                sleep_fn=lambda _s: None,
                now_fn=lambda: datetime(2026, 12, 7, 15, 1),
            )

        self.assertEqual(code, "654321")
        self.assertEqual(launch_calls, [{"headless": True}])
        self.assertNotIn("channel", launch_calls[0])
        self.assertNotIn("proxy", launch_calls[0])
        self.assertNotIn("args", launch_calls[0])
        self.assertEqual(context_calls, [{}])

    def test_android_profile_stats_and_mumu_randomizer(self):
        xml_sample = """<hierarchy>
            <node text="@testcreator_vn" content-desc="" resource-id="" class="android.widget.TextView" bounds="[0,0][100,40]" />
            <node text="12.5K" content-desc="" resource-id="" class="android.widget.TextView" bounds="[0,50][100,90]" />
            <node text="Followers" content-desc="" resource-id="" class="android.widget.TextView" bounds="[0,95][100,130]" />
            <node text="340" content-desc="" resource-id="" class="android.widget.TextView" bounds="[120,50][220,90]" />
            <node text="Likes" content-desc="" resource-id="" class="android.widget.TextView" bounds="[120,95][220,130]" />
        </hierarchy>"""
        nodes = parse_ui_nodes(xml_sample)
        stats = extract_android_profile_stats(nodes)
        self.assertEqual(stats["username"], "@testcreator_vn")
        self.assertEqual(stats["followers_raw"], "12.5K")
        self.assertEqual(stats["likes_raw"], "340")

        rng = random.Random(42)
        devices = [random_device_spec(rng) for _ in range(20)]
        for spec in devices:
            self.assertRegex(spec["imei"], r"^[0-9]{15}$")
            self.assertEqual(len(spec["android_id"]), 16)
            self.assertRegex(spec["phone_number"], r"^0[3578][0-9]{8}$")
        self.assertGreater(len({spec["imei"] for spec in devices}), 1)
        self.assertGreater(len({spec["phone_number"] for spec in devices}), 1)

        profiles = [random_hardware_profile(rng) for _ in range(100)]
        self.assertIn("resolution_width", profiles[0])
        self.assertEqual(
            {(int(hw["cpu"]), int(float(hw["ram_gb"]))) for hw in profiles},
            {(4, 4)},
        )

    def test_mumu_rejects_unapplied_cpu_and_ram_configuration(self):
        controller = object.__new__(MuMuController)
        controller._mumu = Mock(side_effect=[
            {},
            {
                "performance_mode": "custom",
                "performance_cpu.custom": "2",
                "performance_mem.custom": "3.000000",
            },
        ])

        with self.assertRaisesRegex(MuMuEngineError, "không xác nhận được cấu hình"):
            controller.apply_hardware_fingerprint("3")

    def test_schedule_picker_reads_three_columns_and_requires_exact_summary(self):
        step07 = importlib.import_module("scripts.07_len_lich_dang_bai")
        planned = datetime(2026, 12, 8, 12, 42)

        def node(label, x, y):
            return {"text": label, "bounds": f"[{x-20},{y-15}][{x+20},{y+15}]"}

        wheel = [
            node("Schedule post", 180, 770), node("Schedule post", 450, 878),
            node("December 8", 214, 1132), node("December 9", 214, 1190),
            node("12", 489, 1132), node("13", 489, 1190),
            node("42", 724, 1132), node("43", 724, 1190),
            node("Done", 450, 1526),
        ]
        selected = step07._schedule_wheels(wheel, 900, 1600, datetime(2026, 12, 7).date())[2]
        self.assertEqual([item[0] for item in selected], [planned.date(), 12, 42])
        summary = [node("Schedule post", 180, 770), node("Dec 8, 12:42", 750, 770)]
        self.assertTrue(step07._configured_schedule_matches(summary, planned))
        self.assertFalse(step07._configured_schedule_matches(summary[:1] + [node("Dec 8, 12:43", 750, 770)], planned))
        self.assertFalse(step07._configured_schedule_matches(summary[:1] + [node("Dec 8, 12:42", 750, 970)], planned))

    def test_video_demo_flow_taps_post_only_after_exact_schedule(self):
        step07 = importlib.import_module("scripts.07_len_lich_dang_bai")
        planned = datetime(2026, 12, 8, 12, 42)
        create = {"text": "Create", "bounds": "[390,1500][510,1585]"}
        upload = {"text": "Upload", "bounds": "[32,348][868,428]"}
        recents = {"text": "Recents", "bounds": "[348,60][550,130]"}
        thumb = {"cls": "android.widget.ImageView", "bounds": "[4,238][299,536]"}
        duration = {"text": "00:06", "bounds": "[225,480][290,527]"}
        first_next = {"text": "Next (1)", "bounds": "[32,1488][868,1576]"}
        editor_next = {"text": "Next", "bounds": "[454,1496][876,1584]"}
        story = {"text": "Your Story", "bounds": "[24,1496][450,1584]"}
        caption = {"text": "Add description...", "cls": "android.widget.EditText", "bounds": "[32,144][610,470]"}
        schedule = {"text": "Schedule post", "bounds": "[82,728][350,801]"}
        post = {"text": "Post", "bounds": "[458,1480][876,1576]"}
        screens = {
            "home": [create], "create": [upload], "gallery": [recents, thumb, duration],
            "selected": [recents, thumb, duration, first_next], "editor": [story, editor_next],
            "draft": [caption, schedule, post], "posted": [{"text": "Your post has been scheduled"}],
            "crash": [{"text": "Restore your experience"}],
        }
        for mode in ("success", "mismatch", "crash"):
            with self.subTest(mode=mode):
                state = {"screen": "home", "summary": ""}
                session = Mock(
                    active_package="studio", studio_package="studio",
                    device_spec={"resolution_width": "900", "resolution_height": "1600"},
                )
                session.foreground_package.return_value = "studio"
                actions = []

                def snapshot():
                    nodes = list(screens[state["screen"]])
                    if state["screen"] == "draft" and state["summary"]:
                        nodes.append({"text": state["summary"], "bounds": "[660,744][840,795]"})
                    return nodes

                def tap(node, **kwargs):
                    actions.append((node, kwargs))
                    if node == post:
                        state["screen"] = "crash" if mode == "crash" else "posted"
                    else:
                        for target, screen in (
                            (create, "create"), (upload, "gallery"), (thumb, "selected"),
                            (first_next, "editor"), (editor_next, "draft"),
                        ):
                            if node == target:
                                state["screen"] = screen
                                break
                    return True

                def apply_schedule(*_):
                    state["summary"] = "Dec 8, 12:41" if mode == "mismatch" else "Dec 8, 12:42"

                session.dump_nodes.side_effect = snapshot
                session.tap_node.side_effect = tap
                with (
                    patch.object(step07.time, "sleep"),
                    patch.object(step07, "capture_step_screenshot"),
                    patch.object(step07, "_apply_editor_audio"),
                    patch.object(step07, "_configure_android_schedule_time", side_effect=apply_schedule),
                    patch.object(step07, "_configure_upload_options"),
                ):
                    if mode == "success":
                        step07._schedule_one_video_on_android(Mock(), session, Path("Video mẫu.mp4"), planned, "", "#fyp", 1, 1)
                    else:
                        with self.assertRaises(AutopostStepError):
                            step07._schedule_one_video_on_android(Mock(), session, Path("Video mẫu.mp4"), planned, "", "#fyp", 1, 1)

                self.assertIn((thumb, {"bias_x": 0.89, "bias_y": 0.13}), actions)
                self.assertLess(actions.index((create, {})), actions.index((upload, {})))
                self.assertLess(actions.index((first_next, {})), actions.index((editor_next, {})))
                self.assertEqual(actions.count((post, {})), 0 if mode == "mismatch" else 1)
                session.input_text.assert_called_once_with("Video mẫu #fyp", node=caption, clear=True)

    def test_schedule_demo_sets_day_hour_and_minute_before_done(self):
        from datetime import timedelta

        step07 = importlib.import_module("scripts.07_len_lich_dang_bai")
        planned = (datetime.now() + timedelta(days=1)).replace(hour=12, minute=42, second=0, microsecond=0)
        day = f"{planned:%B} {planned.day}"

        def node(label, x, y):
            return {"text": label, "bounds": f"[{x-20},{y-15}][{x+20},{y+15}]"}

        done = node("Done", 450, 1526)
        common = [node("Schedule post", 180, 770), node("Schedule post", 450, 878), done]
        session = Mock(device_spec={"resolution_width": "900", "resolution_height": "1600"})
        session.dump_nodes.side_effect = [
            common + [node("Today", 214, 1132), node(day, 214, 1190), node("11", 489, 1132), node("41", 724, 1132)],
            common + [node(day, 214, 1132), node("11", 489, 1132), node("12", 489, 1190), node("41", 724, 1132)],
            common + [node(day, 214, 1132), node("12", 489, 1132), node("41", 724, 1132), node("42", 724, 1190)],
            common + [node(day, 214, 1132), node("12", 489, 1132), node("42", 724, 1132)],
            [node("Schedule post", 180, 770), node(f"{planned:%b} {planned.day}, 12:42", 750, 770)],
        ]
        with patch.object(step07.time, "sleep"):
            step07._configure_android_schedule_time(Mock(), session, planned)

        self.assertEqual([call.args for call in session.tap.call_args_list], [(214, 1190), (489, 1190), (724, 1190)])
        session.tap_node.assert_called_once_with(done)

    def test_profile_toggle_skips_avatar_name_and_bio_when_disabled(self):
        valid, _ = parse_accounts_text(USER_SAMPLE_ROW)
        step05 = importlib.import_module("scripts.05_vao_profile_doi_avatar")
        step06 = importlib.import_module("scripts.06_doi_ten_va_tieu_su")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ctx = ActionContext(
                account=valid[0],
                data_dir=tmp_dir,
                profiles_root=tmp_dir / "profiles",
                enable_setup_profile=False,
                logged_in=True,
                mumu_session=object(),
            )
            step05.run(ctx)
            step06.run(ctx)
            self.assertFalse(ctx.avatar_updated)
            self.assertFalse(ctx.name_updated)
            self.assertFalse(ctx.bio_updated)

    def test_random_video_selection_without_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            vdir = Path(tmp)
            for idx in range(1, 11):
                (vdir / f"video_{idx}.mp4").write_bytes(b"fake-video-bytes")

            chosen_a = pick_random_videos_in_folder(vdir, 4, rng=random.Random(101))
            chosen_b = pick_random_videos_in_folder(vdir, 4, rng=random.Random(202))
            self.assertEqual(len(chosen_a), 4)
            self.assertEqual(len(set(chosen_a)), 4)
            self.assertEqual(len(chosen_b), 4)
            self.assertNotEqual([p.name for p in chosen_a], [p.name for p in chosen_b])

            chosen_all = pick_random_videos_in_folder(vdir, 25, rng=random.Random(303))
            self.assertEqual(len(chosen_all), 10)
            self.assertEqual(len(set(chosen_all)), 10)

    def test_parse_tiktok_count_formats(self):
        self.assertEqual(parse_tiktok_count(0), 0)
        self.assertEqual(parse_tiktok_count("0"), 0)
        self.assertEqual(parse_tiktok_count("1,234"), 1234)
        self.assertEqual(parse_tiktok_count("1.234"), 1234)
        self.assertEqual(parse_tiktok_count("12.5K"), 12500)
        self.assertEqual(parse_tiktok_count("1,2 Tr"), 1_200_000)
        self.assertEqual(parse_tiktok_count("3.4M"), 3_400_000)
        self.assertEqual(parse_tiktok_count("2.1B"), 2_100_000_000)
        self.assertEqual(parse_tiktok_count("1,5 Tỷ"), 1_500_000_000)
        self.assertEqual(parse_tiktok_count(1500), 1500)
        self.assertIsNone(parse_tiktok_count(None))
        self.assertIsNone(parse_tiktok_count("-"))

    def test_excel_report_columns_zero_values_and_json_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            legacy_json = tmp_dir / "autopost_records.json"
            legacy_json.write_text(
                json.dumps(
                    [
                        {
                            "updated_at": "2026-11-25 10:00:00",
                            "email": "demo12@example.test",
                            "username": "@olduser",
                            "status": "Chờ chạy",
                        }
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            tracker = AutopostTracker(tmp_dir)
            migrated = tracker.get("demo12@example.test")
            self.assertIsNotNone(migrated)
            self.assertIn("reg_line", migrated)
            self.assertIn("last_login_at", migrated)

            reg_full = "Demo02@example.test|DemoPass04|M.C547_BAY.0.U.TEST_REFRESH_TOKEN_05|cid-123"
            _, ok = tracker.upsert(
                "demo02@example.test",
                username="@demo_handle_02",
                password="DemoPass04@123",
                reg_line=reg_full,
                last_login_at="2026-11-26 13:50:00",
                last_scheduled_count=5,
                last_scheduled_date="28/11/2026 14:30",
                followers_count=0,
                likes_count=0,
                status="Hoàn tất",
            )
            self.assertTrue(ok)
            self.assertTrue(tracker.report_excel_path.is_file())
            self.assertTrue(tracker.excel_path.is_file())

            wb_rep = openpyxl.load_workbook(tracker.report_excel_path, data_only=True)
            try:
                ws = wb_rep.active
                headers = [ws.cell(row=1, column=c).value for c in range(1, len(REPORT_HEADERS) + 1)]
                self.assertEqual(headers, list(REPORT_HEADERS))

                target_row = None
                for r in range(2, ws.max_row + 1):
                    if ws.cell(row=r, column=1).value == "demo02@example.test":
                        target_row = [ws.cell(row=r, column=c).value for c in range(1, len(REPORT_HEADERS) + 1)]
                        break
                self.assertEqual(
                    target_row,
                    [
                        "demo02@example.test",
                        "@demo_handle_02",
                        "DemoPass04@123",
                        reg_full,
                        "2026-11-26 13:50:00",
                        5,
                        "28/11/2026 14:30",
                        0,
                        0,
                        "Hoàn tất",
                    ],
                )
            finally:
                wb_rep.close()

            wb_trk = openpyxl.load_workbook(tracker.excel_path, data_only=True)
            try:
                ws_t = wb_trk.active
                t_headers = [ws_t.cell(row=1, column=c).value for c in range(1, len(TRACKER_HEADERS) + 1)]
                self.assertEqual(t_headers, list(TRACKER_HEADERS))
            finally:
                wb_trk.close()

    def test_email_timestamp_within_ten_minutes_validation(self):
        from datetime import timezone

        otp_mod = importlib.import_module("scripts.03_lay_ma_otp_hotmail")
        now = datetime(2026, 11, 26, 14, 20, 0)

        fresh_samples = [
            "TikTok · vừa xong · Mã xác minh là 123456",
            "TikTok · just now · Your verification code is 654321",
            "5 phút trước - Your TikTok code: 112233",
            "9 minutes ago - Code 445566",
            "2026-11-26 14:15:00 - TikTok code 778899",
            "2026-11-26 14:28:00 - TikTok code 778899",
            "26/11/2026 14:12:30 - Verification code 223344",
            "14:18 26/11/2026 - Verification code 334455",
            "14:15 - TikTok code 998877",
        ]
        for sample in fresh_samples:
            ok, reason = otp_mod.is_email_within_minutes(sample, max_diff_minutes=10.0, now=now)
            self.assertTrue(ok, f"Expected fresh for {sample!r}, got {ok} ({reason})")

        stale_samples = [
            "15 phút trước - TikTok code 123456",
            "1 giờ trước - TikTok code 123456",
            "2 hours ago - TikTok code 123456",
            "hôm qua - TikTok code 123456",
            "2026-11-26 14:05:00 - TikTok code 123456",
            "2026-11-26 14:35:00 - TikTok code 123456",
            "25/11/2026 14:20:00 - TikTok code 123456",
        ]
        for sample in stale_samples:
            ok, reason = otp_mod.is_email_within_minutes(sample, max_diff_minutes=10.0, now=now)
            self.assertFalse(ok, f"Expected stale for {sample!r}, got {ok} ({reason})")

        # Timezone-aware check (UTC vs +07:00)
        aware_now = datetime(2026, 11, 26, 14, 20, 0, tzinfo=timezone.utc)
        ok_tz, _ = otp_mod.is_email_within_minutes("2026-11-26T14:15:00Z", max_diff_minutes=10.0, now=aware_now)
        self.assertTrue(ok_tz)
        stale_tz, _ = otp_mod.is_email_within_minutes("2026-11-26T13:55:00Z", max_diff_minutes=10.0, now=aware_now)
        self.assertFalse(stale_tz)

        no_ts, _ = otp_mod.is_email_within_minutes("Your TikTok verification code is 766796", now=now)
        self.assertIsNone(no_ts)

    def test_default_otp_wait_is_30_seconds(self):
        valid, _ = parse_accounts_text(USER_SAMPLE_ROW)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ctx = ActionContext(
                account=valid[0],
                data_dir=tmp_dir,
                profiles_root=tmp_dir / "profiles",
            )
            self.assertEqual(ctx.otp_wait_seconds, 30.0)

    def test_tracker_filter_runnable_and_delete_failed_to_rerun(self):
        acc_text = "\n".join(
            [
                "demo13@example.test\tpass1@123\tdemo13@example.test|pass1|tok1|cid1",
                "demo15@example.test\tpass2@123\tdemo15@example.test|pass2|tok2|cid2",
                "demo17@example.test\tpass3@123\tdemo17@example.test|pass3|tok3|cid3",
            ]
        )
        accounts, _ = parse_accounts_text(acc_text)
        self.assertEqual(len(accounts), 3)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            tracker = AutopostTracker(tmp_dir)
            tracker.upsert("demo13@example.test", status="Hoàn tất", stage="08_hoan_tat")
            tracker.upsert("demo15@example.test", status="Lỗi", stage="02_vao_tiktok_va_dang_nhap")

            runnable, skipped_done, skipped_err = tracker.filter_runnable_accounts(accounts)
            self.assertEqual([a.email for a in runnable], ["demo17@example.test"])
            self.assertEqual([a.email for a in skipped_done], ["demo13@example.test"])
            self.assertEqual([a.email for a in skipped_err], ["demo15@example.test"])

            deleted, ok = tracker.delete_records(["demo15@example.test"])
            self.assertEqual(deleted, 1)
            self.assertTrue(ok)

            # Reload from disk to confirm persistence in JSON + Excel files
            reloaded = AutopostTracker(tmp_dir)
            self.assertIsNotNone(reloaded.get("demo13@example.test"))
            self.assertIsNone(reloaded.get("demo15@example.test"))

            runnable2, skipped_done2, skipped_err2 = reloaded.filter_runnable_accounts(accounts)
            self.assertEqual([a.email for a in runnable2], ["demo15@example.test", "demo17@example.test"])
            self.assertEqual([a.email for a in skipped_done2], ["demo13@example.test"])
            self.assertEqual(skipped_err2, [])

            wb_rep = openpyxl.load_workbook(reloaded.report_excel_path, data_only=True)
            try:
                ws = wb_rep.active
                emails_in_rep = [ws.cell(row=r, column=1).value for r in range(2, ws.max_row + 1)]
                self.assertEqual(emails_in_rep, ["demo13@example.test"])
            finally:
                wb_rep.close()

    def test_profile_name_locator_never_selects_username(self):
        step06 = importlib.import_module("scripts.06_doi_ten_va_tieu_su")

        username_metas = [
            {
                "e2e": "edit-profile-username-input",
                "name": "username",
                "id": "",
                "placeholder": "Username",
                "aria_label": "",
                "value": "user123456",
                "row_text": "Username\nwww.tiktok.com/@user123456",
            },
            {
                "e2e": "",
                "name": "",
                "id": "",
                "placeholder": "TikTok ID",
                "aria_label": "",
                "value": "user123456",
                "row_text": "Tên người dùng\nwww.tiktok.com/@user123456",
            },
            {
                "e2e": "",
                "name": "",
                "id": "",
                "placeholder": "",
                "aria_label": "",
                "value": "user123456",
                "row_text": "",
            },
        ]
        for meta in username_metas:
            self.assertTrue(
                step06._is_username_field_meta(meta, known_handle="@user123456"),
                f"Expected username rejection for {meta}",
            )
            self.assertFalse(step06._is_name_field_meta(meta))

        name_metas = [
            {
                "e2e": "edit-profile-name-input",
                "name": "",
                "id": "",
                "placeholder": "Name",
                "aria_label": "",
                "value": "User",
                "row_text": "Name\nYour nickname can only be changed once every 7 days.",
            },
            {
                "e2e": "",
                "name": "",
                "id": "",
                "placeholder": "Tên",
                "aria_label": "",
                "value": "Nguyễn Văn A",
                "row_text": "Tên\nBiệt danh chỉ có thể thay đổi mỗi 7 ngày một lần.",
            },
        ]
        for meta in name_metas:
            self.assertFalse(step06._is_username_field_meta(meta, known_handle="@user123456"))
            self.assertTrue(step06._is_name_field_meta(meta))

    def test_birthdate_signup_screen_clicks_red_login_never_types_email(self):
        step02 = importlib.import_module("scripts.02_vao_tiktok_va_dang_nhap")

        combined_nodes = [
            {"text": "When’s your birthdate?", "desc": "", "cls": "android.widget.TextView", "bounds": "[60,120][660,180]"},
            {"text": "Birthday", "desc": "", "cls": "android.widget.EditText", "bounds": "[60,340][660,410]"},
            {"text": "Continue", "desc": "", "cls": "android.widget.Button", "bounds": "[60,460][660,520]"},
            {
                "text": "Already have an account? Log in",
                "desc": "",
                "cls": "android.widget.TextView",
                "bounds": "[120,560][600,610]",
            },
        ]
        self.assertTrue(step02.is_birthdate_or_signup_screen(combined_nodes))
        node_c, bias_c = step02.find_red_login_link_on_signup(combined_nodes)
        self.assertIsNotNone(node_c)
        self.assertEqual(node_c["text"], "Already have an account? Log in")
        self.assertGreaterEqual(bias_c, 0.8)

        split_nodes = [
            {"text": "When's your birthdate?", "desc": "", "cls": "android.widget.TextView", "bounds": "[60,120][660,180]"},
            {"text": "", "desc": "", "cls": "android.widget.EditText", "bounds": "[60,340][660,410]"},
            {"text": "Already have an account?", "desc": "", "cls": "android.widget.TextView", "bounds": "[120,560][460,610]"},
            {"text": "Log in", "desc": "", "cls": "android.widget.TextView", "bounds": "[465,560][590,610]"},
        ]
        self.assertTrue(step02.is_birthdate_or_signup_screen(split_nodes))
        node_s, bias_s = step02.find_red_login_link_on_signup(split_nodes)
        self.assertIsNotNone(node_s)
        self.assertEqual(node_s["text"], "Log in")
        self.assertEqual(bias_s, 0.5)

    def test_login_method_and_phone_tab_detection(self):
        step02 = importlib.import_module("scripts.02_vao_tiktok_va_dang_nhap")

        popup_nodes = [
            {"text": "Log in to TikTok Studio", "desc": "", "cls": "android.widget.TextView", "bounds": "[60,180][660,240]"},
            {"text": "Use phone / email / username", "desc": "", "cls": "android.widget.TextView", "bounds": "[60,300][660,370]"},
        ]
        opt = step02.find_email_username_option(popup_nodes)
        self.assertIsNotNone(opt)
        self.assertEqual(opt["text"], "Use phone / email / username")

        phone_tab_nodes = [
            {"text": "Phone", "desc": "", "cls": "android.widget.TextView", "bounds": "[60,120][350,180]"},
            {"text": "Email / Username", "desc": "", "cls": "android.widget.TextView", "bounds": "[360,120][660,180]"},
            {"text": "Phone number", "desc": "", "cls": "android.widget.EditText", "bounds": "[150,240][660,310]"},
            {"text": "Send code", "desc": "", "cls": "android.widget.Button", "bounds": "[60,380][660,450]"},
        ]
        self.assertTrue(step02.is_phone_only_login_tab(phone_tab_nodes))
        opt2 = step02.find_email_username_option(phone_tab_nodes)
        self.assertIsNotNone(opt2)
        self.assertEqual(opt2["text"], "Email / Username")

    def test_soft_stop_force_delete_and_orphan_vm_cleanup(self):
        step08 = importlib.import_module("scripts.08_dong_shardx_va_luu_ket_qua")
        valid, _ = parse_accounts_text(USER_SAMPLE_ROW)

        class FakeController:
            def __init__(self):
                self.deleted: list[str] = []
                self.shutdowns: list[str] = []

            def shutdown_and_delete_vm(self, vm_index: str, on_progress=None):
                self.deleted.append(str(vm_index))

            def shutdown_vm(self, vm_index: str, on_progress=None):
                self.shutdowns.append(str(vm_index))

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            soft_ev = threading.Event()
            force_ev = threading.Event()
            ctx = ActionContext(
                account=valid[0],
                data_dir=tmp_dir,
                profiles_root=tmp_dir / "profiles",
                soft_stop_event=soft_ev,
                force_delete_event=force_ev,
            )
            self.assertFalse(ctx.should_keep_vm_open())
            soft_ev.set()
            self.assertTrue(ctx.should_keep_vm_open())
            force_ev.set()
            self.assertFalse(ctx.should_keep_vm_open())

            # MuMuDeviceSession.close(keep_open=True) keeps temp VM open and leaves _closed=False
            # so a subsequent close(keep_open=False, force_delete=True) deletes temp VM #2.
            ctrl = FakeController()
            sess = MuMuDeviceSession(
                controller=ctrl,
                vm_index="2",
                vm_name="MuMu-2",
                serial="127.0.0.1:16448",
                template_index="0",
                delete_vm_after=True,
            )
            sess.close(keep_open=True)
            self.assertEqual(ctrl.deleted, [])
            sess.close(keep_open=False, force_delete=True)
            self.assertEqual(ctrl.deleted, ["2"])

            # Never delete Template VM #0 even with force_delete=True
            tpl_ctrl = FakeController()
            tpl_sess = MuMuDeviceSession(
                controller=tpl_ctrl,
                vm_index="0",
                vm_name="MuMu-0",
                serial="127.0.0.1:16384",
                template_index="0",
                delete_vm_after=True,
            )
            tpl_sess.close(keep_open=False, force_delete=True)
            self.assertEqual(tpl_ctrl.deleted, [])
            self.assertEqual(tpl_ctrl.shutdowns, ["0"])

            # Step 08 orphan VM cleanup when mumu_session is None but vm_index="3" != template "0"
            orphan_ctrl = FakeController()
            orphan_ctx = ActionContext(
                account=valid[0],
                data_dir=tmp_dir,
                profiles_root=tmp_dir / "profiles",
                mumu_controller=orphan_ctrl,
                template_vm_index="0",
                delete_vm_after=True,
                vm_index="3",
                mumu_session=None,
            )
            step08.run(orphan_ctx)
            self.assertEqual(orphan_ctrl.deleted, ["3"])
            self.assertEqual(orphan_ctx.vm_index, "")

    def test_topmost_overlay_layer_beats_underlying_birthdate_signup(self):
        step02 = importlib.import_module("scripts.02_vao_tiktok_va_dang_nhap")

        # Layer chìm: màn hình "When’s your birthdate?" + "Already have an account? Log in"
        # Layer nổi: modal "Log in to TikTok Studio" + "Use phone / email / username" + "Don’t have an account? Sign up"
        stacked_nodes = [
            {"text": "When’s your birthdate?", "desc": "", "cls": "android.widget.TextView", "bounds": "[60,120][660,180]", "enabled": "true"},
            {"text": "Birthday", "desc": "", "cls": "android.widget.EditText", "bounds": "[60,340][660,410]", "enabled": "true"},
            {"text": "Continue", "desc": "", "cls": "android.widget.Button", "bounds": "[60,460][660,520]", "enabled": "true"},
            {
                "text": "Already have an account? Log in",
                "desc": "",
                "cls": "android.widget.TextView",
                "bounds": "[120,560][600,610]",
                "enabled": "true",
            },
            # --- Overlay trên cùng ---
            {"text": "Log in to TikTok Studio", "desc": "", "cls": "android.widget.TextView", "bounds": "[60,100][660,180]", "enabled": "true"},
            {"text": "Use phone / email / username", "desc": "", "cls": "android.widget.TextView", "bounds": "[80,280][640,360]", "enabled": "true"},
            {"text": "Continue with Facebook", "desc": "", "cls": "android.widget.TextView", "bounds": "[80,390][640,470]", "enabled": "true"},
            {"text": "Continue with Google", "desc": "", "cls": "android.widget.TextView", "bounds": "[80,500][640,580]", "enabled": "true"},
            {"text": "Don’t have an account? Sign up", "desc": "", "cls": "android.widget.TextView", "bounds": "[120,900][600,960]", "enabled": "true"},
        ]

        active_nodes = step02.extract_topmost_login_layer(stacked_nodes)
        active_texts = [n["text"] for n in active_nodes]
        self.assertEqual(active_texts[0], "Log in to TikTok Studio")
        self.assertNotIn("Already have an account? Log in", active_texts)
        self.assertFalse(step02.is_birthdate_or_signup_screen(active_nodes))
        self.assertFalse(step02.is_birthdate_or_signup_screen(stacked_nodes))

        opt = step02.find_email_username_option(active_nodes)
        self.assertIsNotNone(opt)
        self.assertEqual(opt["text"], "Use phone / email / username")

        # Kịch bản 3 layer chồng nhau: Birthdate (đáy) -> Popup (giữa) -> Form Phone / Email / Username (đỉnh)
        three_layer_nodes = stacked_nodes + [
            {"text": "Log in", "desc": "", "cls": "android.widget.TextView", "bounds": "[60,80][660,140]", "enabled": "true"},
            {"text": "Phone", "desc": "", "cls": "android.widget.TextView", "bounds": "[60,160][350,220]", "enabled": "true"},
            {"text": "Email / Username", "desc": "", "cls": "android.widget.TextView", "bounds": "[360,160][660,220]", "enabled": "true"},
            {"text": "Phone number", "desc": "", "cls": "android.widget.EditText", "bounds": "[140,260][660,330]", "enabled": "true"},
            {"text": "Send code", "desc": "", "cls": "android.widget.Button", "bounds": "[60,400][660,470]", "enabled": "true"},
        ]
        top_form = step02.extract_topmost_login_layer(three_layer_nodes)
        top_texts = [n["text"] for n in top_form]
        self.assertNotIn("Use phone / email / username", top_texts)
        self.assertNotIn("Already have an account? Log in", top_texts)
        self.assertIn("Email / Username", top_texts)
        self.assertTrue(step02.is_phone_only_login_tab(top_form))
        chosen_tab = step02.find_email_username_option(top_form)
        self.assertIsNotNone(chosen_tab)
        self.assertEqual(chosen_tab["text"], "Email / Username")

        # find_node(prefer_topmost=True) ưu tiên node ở sau (layer cao hơn) khi trùng text
        dup_nodes = [
            {"text": "Log in", "desc": "", "cls": "android.widget.Button", "bounds": "[0,0][100,50]", "enabled": "true"},
            {"text": "Log in", "desc": "", "cls": "android.widget.Button", "bounds": "[0,500][100,550]", "enabled": "true"},
        ]
        picked = find_node(dup_nodes, re.compile(r"^Log in$"), prefer_topmost=True)
        self.assertEqual(picked["bounds"], "[0,500][100,550]")

    def test_dismiss_popups_never_closes_login_overlay_x_button(self):
        step02 = importlib.import_module("scripts.02_vao_tiktok_va_dang_nhap")

        class FakeSession:
            def __init__(self):
                self.tapped: list[dict[str, str]] = []

            def tap_node(self, node, **_kwargs):
                self.tapped.append(node)
                return True

        # Đúng cấu trúc ảnh chụp 2: popup nổi "Log in to TikTok Studio" có nút "✕" (desc="Close") ở góc phải trên
        overlay_with_close = [
            {"text": "", "desc": "Help", "cls": "android.widget.ImageView", "bounds": "[30,60][110,130]", "enabled": "true"},
            {"text": "", "desc": "Close", "cls": "android.widget.ImageView", "bounds": "[610,60][690,130]", "enabled": "true"},
            {"text": "Log in to TikTok Studio", "desc": "", "cls": "android.widget.TextView", "bounds": "[60,180][660,250]", "enabled": "true"},
            {"text": "Use phone / email / username", "desc": "", "cls": "android.widget.TextView", "bounds": "[80,320][640,390]", "enabled": "true"},
            {"text": "Continue with Facebook", "desc": "", "cls": "android.widget.TextView", "bounds": "[80,420][640,490]", "enabled": "true"},
            {"text": "Continue with Google", "desc": "", "cls": "android.widget.TextView", "bounds": "[80,520][640,590]", "enabled": "true"},
            {"text": "Don’t have an account? Sign up", "desc": "", "cls": "android.widget.TextView", "bounds": "[120,900][600,960]", "enabled": "true"},
        ]

        sess = FakeSession()
        self.assertEqual(step02._dismiss_common_popups(sess, overlay_with_close, allow_welcome=False), "")
        self.assertEqual(step02._dismiss_common_popups(sess, overlay_with_close, allow_welcome=True), "")
        self.assertEqual(sess.tapped, [])

        opt = step02.find_email_username_option(overlay_with_close)
        self.assertIsNotNone(opt)
        self.assertEqual(opt["text"], "Use phone / email / username")

        # Hộp thoại xin quyền Android vẫn được bấm bình thường kể cả khi allow_welcome=False
        perm_nodes = [
            {"text": "While using the app", "desc": "", "cls": "android.widget.Button", "bounds": "[80,700][640,770]", "enabled": "true"},
        ]
        self.assertEqual(step02._dismiss_common_popups(sess, perm_nodes, allow_welcome=False), "While using the app")
        self.assertEqual(len(sess.tapped), 1)

    def test_verify_email_otp_screen_detection_and_target_coords(self):
        step02 = importlib.import_module("scripts.02_vao_tiktok_va_dang_nhap")
        step04 = importlib.import_module("scripts.04_nhap_ma_otp_dang_nhap")

        verify_email_stacked = [
            # Layer cũ bị che bên dưới
            {"text": "Email / Username", "desc": "", "cls": "android.widget.TextView", "bounds": "[360,160][660,220]", "enabled": "true"},
            {"text": "Email or username", "desc": "", "cls": "android.widget.EditText", "bounds": "[60,260][660,330]", "enabled": "true"},
            # Layer Verify email (như ảnh 6 ô OTP không có EditText)
            {"text": "Verify email", "desc": "", "cls": "android.widget.TextView", "bounds": "[72,220][648,300]", "enabled": "true"},
            {
                "text": "Use the link or enter the code sent to demo08@example.test",
                "desc": "",
                "cls": "android.widget.TextView",
                "bounds": "[72,315][648,390]",
                "enabled": "true",
            },
            {"text": "Resend code", "desc": "", "cls": "android.widget.TextView", "bounds": "[72,620][260,670]", "enabled": "true"},
            {"text": "Need help logging in?", "desc": "", "cls": "android.widget.TextView", "bounds": "[72,710][360,760]", "enabled": "true"},
        ]

        top = step02.extract_topmost_login_layer(verify_email_stacked)
        top_texts = [n["text"] for n in top]
        self.assertIn("Verify email", top_texts)
        self.assertNotIn("Email / Username", top_texts)
        self.assertTrue(step02.is_otp_input_screen(top))

        edit_node, coords = step04.find_otp_input_target(verify_email_stacked)
        self.assertIsNone(edit_node)
        self.assertIsNotNone(coords)
        # x = 72 + (648 - 72) * 0.16 = 164 ; y = (390 + 620) / 2 = 505
        self.assertEqual(coords, (164, 505))

    def test_otp_input_stops_before_sending_keys_on_wrong_screen(self):
        step04 = importlib.import_module("scripts.04_nhap_ma_otp_dang_nhap")
        studio = "com.ss.android.tt.creator"
        launcher = "com.android.launcher3"
        otp_nodes = [
            {"text": "Verify email", "cls": "android.widget.TextView"},
            {"text": "Enter 6-digit code", "cls": "android.widget.EditText", "bounds": "[10,10][90,50]"},
        ]

        for packages, nodes, expected_error, tapped in (
            ([launcher], otp_nodes, launcher, False),
            ([studio], [], "không tìm thấy ô nhập mã", False),
            ([studio, launcher], otp_nodes, launcher, True),
        ):
            with self.subTest(packages=packages, nodes=nodes), patch.object(step04.time, "sleep"):
                session = Mock(active_package=studio)
                session.foreground_package.side_effect = packages
                session.dump_nodes.return_value = nodes
                ctx = Mock(logged_in=False, needs_email_otp=True, otp_code="123456", mumu_session=session)
                ctx.otp_app_pid = ""

                with self.assertRaisesRegex(AutopostStepError, expected_error):
                    step04.run(ctx)

                self.assertEqual(session.tap_node.called, tapped)
                session.tap.assert_not_called()
                session.keyevent.assert_not_called()
                ctx.progress.assert_called_once()

    def test_otp_input_sends_six_keys_on_verified_screen(self):
        step04 = importlib.import_module("scripts.04_nhap_ma_otp_dang_nhap")
        studio = "com.ss.android.tt.creator"
        session = Mock(active_package=studio)
        session.foreground_package.return_value = studio
        session.dump_nodes.return_value = [
            {"text": "Verify email", "cls": "android.widget.TextView"},
            {"text": "Enter 6-digit code", "cls": "android.widget.EditText", "bounds": "[10,10][90,50]"},
        ]
        ctx = Mock(logged_in=False, needs_email_otp=True, otp_code="123456", mumu_session=session)
        ctx.captcha_wait_timeout = 1

        with (
            patch.object(step04.time, "sleep"),
            patch.object(step04, "capture_step_screenshot"),
            patch.object(step04, "_is_logged_in_screen", return_value=True),
        ):
            self.assertIs(step04.run(ctx), ctx)

        self.assertEqual([call.args[0] for call in session.keyevent.call_args_list], [8, 9, 10, 11, 12, 13])
        self.assertTrue(ctx.logged_in)

    def test_login_reports_suspended_account_after_email_continue(self):
        step02 = importlib.import_module("scripts.02_vao_tiktok_va_dang_nhap")
        email_field = {"text": "Email address", "cls": "android.widget.EditText"}
        continue_button = {"text": "Continue", "cls": "android.widget.Button"}
        form = [email_field, continue_button]
        session = Mock()
        session.dump_nodes.side_effect = [
            form,
            form,
            [*form, {"text": "Account is currently suspended", "cls": "android.widget.TextView"}],
        ]
        account = parse_accounts_text(USER_SAMPLE_ROW)[0][0]
        ctx = ActionContext(account, Path("."), Path("."), mumu_session=session, save_screenshots=False)
        ctx.sleep_fn = Mock()

        with self.assertRaisesRegex(AutopostStepError, "currently suspended"):
            step02.run(ctx)
        session.tap_node.assert_called_once_with(continue_button)

    def test_blank_otp_screen_must_persist_for_30_seconds(self):
        step04 = importlib.import_module("scripts.04_nhap_ma_otp_dang_nhap")
        studio = "com.ss.android.tt.creator"
        session = Mock(active_package=studio)
        session.foreground_package.return_value = studio
        session.dump_nodes.return_value = [
            {"text": "Verify email", "cls": "android.widget.TextView"},
            {"text": "Enter 6-digit code", "cls": "android.widget.EditText", "bounds": "[10,10][90,50]"},
        ]
        ctx = Mock(logged_in=False, needs_email_otp=True, otp_code="123456", mumu_session=session, captcha_wait_timeout=20)
        image = Image.new("RGB", (720, 1600), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, 720, 25), fill="black")
        png = BytesIO()
        image.save(png, format="PNG")
        session.controller._adb_bytes.return_value = png.getvalue()
        self.assertEqual(step04._blank_screen_color(session), "trắng")

        draw.rectangle((70, 1200, 650, 1300), fill="red")
        button_png = BytesIO()
        image.save(button_png, format="PNG")
        session.controller._adb_bytes.return_value = button_png.getvalue()
        self.assertEqual(step04._blank_screen_color(session), "")
        dark_png = BytesIO()
        Image.new("RGB", (720, 1600), (18, 18, 18)).save(dark_png, format="PNG")
        session.controller._adb_bytes.return_value = dark_png.getvalue()
        self.assertEqual(step04._blank_screen_color(session), "đen")

        elapsed = [0.0]
        def advance(seconds):
            elapsed[0] += seconds
        ctx.sleep_fn = advance
        with (
            patch.object(step04.time, "sleep"),
            patch.object(step04.time, "monotonic", side_effect=lambda: elapsed[0]),
            patch.object(step04, "capture_step_screenshot"),
        ):
            with self.assertRaisesRegex(MuMuBlankScreenError, "đen sau 30 giây"):
                step04.run(ctx)
        self.assertEqual(elapsed[0], 30.0)

    def test_pipeline_restarts_current_account_once_for_white_otp_screen(self):
        account = parse_accounts_text(USER_SAMPLE_ROW)[0][0]
        ctx = ActionContext(account, Path("."), Path("."), step_delay_range=(0, 0))
        calls = []
        first_session = Mock(vm_index="2")
        first_session.controller.list_vms.return_value = []
        second_session = Mock(vm_index="3")
        sessions = iter((first_session, second_session))
        step01, step02, step03, step04 = ACTION_MODULES[:4]

        def run_step(name, current):
            calls.append(name)
            if name == step01:
                current.mumu_session = next(sessions)
            if name == step03:
                current.otp_code = "123456"
            if name == step04:
                raise MuMuBlankScreenError("white screen")

        def load_step(name):
            return Mock(ACTION_NAME=name, run=lambda current: run_step(name, current))

        with patch("scripts.pipeline._load_action", side_effect=load_step):
            with self.assertRaises(MuMuBlankScreenError):
                run_account_pipeline(ctx, action_modules=ACTION_MODULES[:4])
        self.assertEqual(calls, [*ACTION_MODULES[:4], *ACTION_MODULES[:4], ACTION_MODULES[-1]])
        first_session.close.assert_called_once()
        second_session.close.assert_not_called()

    def test_native_crash_matches_only_the_otp_process(self):
        controller = Mock()
        studio = "com.ss.android.tt.creator"
        session = MuMuDeviceSession(controller, "1", "Android Device", "adb")
        controller._adb.return_value = Mock(
            returncode=0,
            stdout=(
                f"ApplicationExitInfo #0:\n pid=6399\n process={studio}\n reason=5 (APP CRASH(NATIVE))\n"
                f"ApplicationExitInfo #1:\n pid=4096\n process={studio}:jobInfoSchedulerService\n"
                " reason=5 (APP CRASH(NATIVE))\n"
                f"ApplicationExitInfo #2:\n pid=3182\n process={studio}\n reason=10 (USER REQUESTED)\n"
            ),
        )
        self.assertTrue(session.app_pid_had_native_crash(studio, "6399"))
        self.assertFalse(session.app_pid_had_native_crash(studio, "4096"))
        self.assertFalse(session.app_pid_had_native_crash(studio, "3182"))

    def test_foreground_package_uses_current_window_focus(self):
        controller = Mock()
        session = MuMuDeviceSession(controller, "1", "Android Device", "adb")
        controller._adb.return_value = Mock(
            returncode=0,
            stdout=(
                "  mCurrentFocus=Window{abc u0 com.android.launcher3/.Launcher}\n"
                "  mFocusedApp=ActivityRecord{def u0 com.ss.android.tt.creator/.Main}\n"
            ),
        )
        self.assertEqual(session.foreground_package(), "com.android.launcher3")
        controller._adb.return_value.stdout = "  mCurrentFocus=null\n"
        self.assertEqual(session.foreground_package(), "")

    def test_studio_manage_avatar_and_change_photo_bottom_sheet(self):
        step05 = importlib.import_module("scripts.05_vao_profile_doi_avatar")

        # Ảnh 1: Màn hình Manage có text+desc trùng nhau ("Manage"/"Manage"), Search + Avatar tròn góc trên phải, tab Manage góc dưới phải
        manage_nodes = [
            {"text": "Manage", "desc": "Manage", "id": "", "cls": "android.widget.TextView", "bounds": "[36,90][220,160]", "clickable": "false", "enabled": "true"},
            {"text": "", "desc": "Search", "id": "com.ss.android.tt.creator:id/btn_search", "cls": "android.widget.ImageView", "bounds": "[540,95][600,155]", "clickable": "true", "enabled": "true"},
            {"text": "", "desc": "", "id": "com.ss.android.tt.creator:id/iv_entry", "cls": "android.widget.ImageView", "bounds": "[624,95][684,155]", "clickable": "true", "enabled": "true"},
            {"text": "Posts", "desc": "Posts", "id": "", "cls": "android.widget.TextView", "bounds": "[100,200][260,250]", "clickable": "true", "enabled": "true"},
            {"text": "Comments", "desc": "Comments", "id": "", "cls": "android.widget.TextView", "bounds": "[420,200][620,250]", "clickable": "true", "enabled": "true"},
            {"text": "No posts yet", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[240,700][480,750]", "clickable": "false", "enabled": "true"},
            {"text": "Home", "desc": "Home", "id": "", "cls": "android.widget.TextView", "bounds": "[20,1210][130,1275]", "clickable": "true", "enabled": "true"},
            {"text": "Manage", "desc": "Manage", "id": "", "cls": "android.widget.TextView", "bounds": "[580,1210][710,1275]", "clickable": "true", "enabled": "true"},
        ]
        sw, sh = step05.get_screen_size(manage_nodes)
        self.assertEqual((sw, sh), (720, 1280))
        self.assertTrue(step05._is_on_manage_screen(manage_nodes, sh))
        m_tab, _ = step05.find_manage_bottom_tab(manage_nodes, sw, sh)
        self.assertIsNotNone(m_tab)
        self.assertEqual(m_tab["bounds"], "[580,1210][710,1275]")

        av_node, _ = step05.find_studio_avatar_icon(manage_nodes, sw, sh)
        self.assertIsNotNone(av_node)
        self.assertEqual(av_node["bounds"], "[624,95][684,155]")

        # Kiểm tra navigate_to_android_profile chỉ bấm Manage 1 lần -> bấm Avatar tròn góc trên phải 1 lần -> tới Profile (có Edit profile)
        home_nodes = [
            {"text": "Upload", "desc": "", "id": "", "cls": "android.widget.Button", "bounds": "[40,360][680,440]", "clickable": "true", "enabled": "true"},
            {"text": "Home", "desc": "Home", "id": "", "cls": "android.widget.TextView", "bounds": "[20,1210][130,1275]", "clickable": "true", "enabled": "true"},
            {"text": "Manage", "desc": "Manage", "id": "", "cls": "android.widget.TextView", "bounds": "[580,1210][710,1275]", "clickable": "true", "enabled": "true"},
        ]
        profile_nodes = [
            {"text": "@demo_handle_02", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[200,260][520,310]", "clickable": "false", "enabled": "true"},
            {"text": "Edit profile", "desc": "", "id": "", "cls": "android.widget.Button", "bounds": "[240,340][480,400]", "clickable": "true", "enabled": "true"},
            {"text": "Manage", "desc": "Manage", "id": "", "cls": "android.widget.TextView", "bounds": "[580,1210][710,1275]", "clickable": "true", "enabled": "true"},
        ]

        class FakeNavSession:
            def __init__(self):
                self.screen = "home"
                self.taps = []
                self.device_spec = {"resolution_width": "720", "resolution_height": "1280"}

            def dump_nodes(self):
                if self.screen == "home":
                    return home_nodes
                if self.screen == "manage":
                    return manage_nodes
                return profile_nodes

            def tap_node(self, node, **_kw):
                self.taps.append(("node", node.get("bounds")))
                if self.screen == "home" and node.get("bounds") == "[580,1210][710,1275]":
                    self.screen = "manage"
                elif self.screen == "manage" and node.get("bounds") == "[624,95][684,155]":
                    self.screen = "profile"
                return True

            def tap(self, x, y):
                self.taps.append(("xy", (x, y)))
                if self.screen == "manage":
                    self.screen = "profile"

        valid, _ = parse_accounts_text(USER_SAMPLE_ROW)
        with tempfile.TemporaryDirectory() as tmp:
            nav_ctx = ActionContext(
                account=valid[0],
                data_dir=Path(tmp),
                profiles_root=Path(tmp) / "profiles",
                sleep_fn=lambda _s: None,
            )
            fake_nav = FakeNavSession()
            found_handle = step05.navigate_to_android_profile(nav_ctx, fake_nav)
            self.assertEqual(found_handle, "@demo_handle_02")
            self.assertEqual(
                fake_nav.taps,
                [("node", "[580,1210][710,1275]"), ("node", "[624,95][684,155]")],
            )

        # Ảnh 3: Layer bottom-sheet nổi lên trên Edit profile ("Take photo", "Select from Gallery", "View photo", "Cancel")
        bottom_sheet_nodes = [
            {"text": "Edit profile", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[240,80][480,140]", "clickable": "false", "enabled": "true"},
            {"text": "Change photo", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[250,360][470,410]", "clickable": "true", "enabled": "true"},
            {"text": "Name", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[36,520][140,570]", "clickable": "false", "enabled": "true"},
            {"text": "Username", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[36,610][200,660]", "clickable": "false", "enabled": "true"},
            {"text": "Bio", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[36,800][110,850]", "clickable": "false", "enabled": "true"},
            {"text": "Take photo", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[200,920][520,985]", "clickable": "true", "enabled": "true"},
            {"text": "Select from Gallery", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[180,1010][540,1075]", "clickable": "true", "enabled": "true"},
            {"text": "View photo", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[200,1100][520,1165]", "clickable": "true", "enabled": "true"},
            {"text": "Cancel", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[240,1190][480,1260]", "clickable": "true", "enabled": "true"},
        ]
        self.assertTrue(step05.has_change_photo_bottom_sheet(bottom_sheet_nodes))
        self.assertFalse(step05._is_on_edit_profile_screen(bottom_sheet_nodes))
        self.assertTrue(step05._is_on_edit_profile_screen(bottom_sheet_nodes, allow_overlay=True))
        gal_opt = step05.find_select_from_gallery_option(bottom_sheet_nodes)
        self.assertIsNotNone(gal_opt)
        self.assertEqual(gal_opt["text"], "Select from Gallery")
        self.assertIsNone(step05._pick_first_gallery_thumbnail(bottom_sheet_nodes, 720, 1280))

    def test_edit_profile_name_right_arrow_bio_save_and_back_button(self):
        step06 = importlib.import_module("scripts.06_doi_ten_va_tieu_su")

        # Ảnh 2: Màn hình Edit profile (mũi tên <- góc trên trái, Change photo, Name + '>', Username + '>', Bio + Add a bio + '>')
        edit_profile_nodes = [
            {"text": "", "desc": "Back", "id": "com.ss.android.tt.creator:id/iv_back", "cls": "android.widget.ImageView", "bounds": "[24,72][96,144]", "clickable": "true", "enabled": "true"},
            {"text": "Edit profile", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[250,80][470,136]", "clickable": "false", "enabled": "true"},
            {"text": "Change photo", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[250,360][470,410]", "clickable": "true", "enabled": "true"},
            {"text": "Name", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[36,520][140,575]", "clickable": "false", "enabled": "true"},
            {"text": "user8352481108306", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[410,520][660,575]", "clickable": "true", "enabled": "true"},
            {"text": "", "desc": "", "id": "com.ss.android.tt.creator:id/arrow_name", "cls": "android.widget.ImageView", "bounds": "[668,525][698,570]", "clickable": "true", "enabled": "true"},
            {"text": "Username", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[36,610][200,665]", "clickable": "false", "enabled": "true"},
            {"text": "user8352481108306", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[410,610][660,665]", "clickable": "true", "enabled": "true"},
            {"text": "", "desc": "", "id": "com.ss.android.tt.creator:id/arrow_username", "cls": "android.widget.ImageView", "bounds": "[668,615][698,660]", "clickable": "true", "enabled": "true"},
            {"text": "Bio", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[36,800][110,855]", "clickable": "false", "enabled": "true"},
            {"text": "Add a bio", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[530,800][660,855]", "clickable": "true", "enabled": "true"},
            {"text": "", "desc": "", "id": "com.ss.android.tt.creator:id/arrow_bio", "cls": "android.widget.ImageView", "bounds": "[668,805][698,850]", "clickable": "true", "enabled": "true"},
            {"text": "Cancel", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[24,1210][120,1270]", "clickable": "true", "enabled": "true"},
        ]

        name_node, name_xy = step06.find_profile_row_tap_target(
            edit_profile_nodes,
            re.compile(r"^(?:name|tên|nickname|biệt\s*danh|add\s+name|thêm\s+tên)$", re.I),
            screen_w=720,
            screen_h=1280,
            exclude_username=True,
            known_handle="@user8352481108306",
        )
        self.assertIsNotNone(name_node)
        self.assertEqual(name_node["id"], "com.ss.android.tt.creator:id/arrow_name")
        self.assertIsNone(name_xy)

        bio_node, _ = step06.find_profile_row_tap_target(
            edit_profile_nodes,
            re.compile(r"^(?:bio|tiểu\s*sử)$", re.I),
            screen_w=720,
            screen_h=1280,
        )
        self.assertIsNotNone(bio_node)
        self.assertEqual(bio_node["id"], "com.ss.android.tt.creator:id/arrow_bio")

        back_node, _ = step06.find_top_left_back_button(edit_profile_nodes, 720, 1280)
        self.assertIsNotNone(back_node)
        self.assertEqual(back_node["id"], "com.ss.android.tt.creator:id/iv_back")

        save_subscreen_nodes = [
            {"text": "Cancel", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[24,80][140,140]", "clickable": "true", "enabled": "true"},
            {"text": "Name", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[290,80][430,140]", "clickable": "false", "enabled": "true"},
            {"text": "Save", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[600,80][696,140]", "clickable": "true", "enabled": "true"},
            {"text": "user8352481108306", "desc": "", "id": "", "cls": "android.widget.EditText", "bounds": "[36,220][684,300]", "clickable": "true", "enabled": "true"},
        ]
        save_btn = step06.find_top_right_save_button(save_subscreen_nodes, 720, 1280)
        self.assertIsNotNone(save_btn)
        self.assertEqual(save_btn["text"], "Save")

    def test_display_name_editor_clears_handle_like_name_and_saves_new_value(self):
        step06 = importlib.import_module("scripts.06_doi_ten_va_tieu_su")
        heading = {"text": "Name", "cls": "android.widget.TextView", "bounds": "[290,80][430,140]"}
        field = {"cls": "android.widget.EditText", "bounds": "[35,216][684,300]"}
        old_field = {**field, "text": "zusername123", "desc": "zusername123"}
        empty_field = {**field, "text": "Name"}
        new_field = {**field, "text": "Trần Minh An"}
        clear = {"text": "×", "id": "avatar:id/button_8", "bounds": "[650,230][690,270]"}
        save = {"text": "Save", "bounds": "[600,80][696,140]"}
        confirm = {"text": "Confirm", "bounds": "[360,860][610,955]"}
        dialog = [{"text": "Set nickname?"}, confirm]
        edit_profile = [{"text": "Edit profile"}, {"text": "Change photo"}]
        session = Mock(device_spec={"resolution_width": "720", "resolution_height": "1520"})
        session.dump_nodes.side_effect = [
            [heading, old_field, clear, {**save, "enabled": "false"}],
            [heading, empty_field, {"text": "0/30"}],
            [heading, new_field, {"text": "Save", "bounds": "[30,1100][300,1200]"}, save],
            dialog,
            dialog,
            edit_profile,
        ]
        ctx = Mock()
        events = Mock()
        for label in ("tap_node", "input_text"):
            events.attach_mock(getattr(session, label), label)
        events.attach_mock(ctx.human_pause, "pause")
        events.attach_mock(ctx.emit_fields, "emit_fields")

        with patch.object(step06.time, "sleep"):
            step06._update_display_name(ctx, session, "Trần Minh An")

        self.assertEqual([call[0] for call in events.mock_calls], [
            "tap_node", "pause", "input_text", "pause", "tap_node", "tap_node", "emit_fields",
        ])
        session.input_text.assert_called_once_with("Trần Minh An", node=empty_field, clear=False)
        self.assertEqual([call.args[0] for call in session.tap_node.call_args_list], [clear, save, confirm])
        self.assertEqual([call.args[0] for call in ctx.emit_stage.call_args_list], ["06_name_save", "06_name_confirm"])
        ctx.emit_fields.assert_called_once_with({
            "display_name": "Trần Minh An", "completed_stage": "06_name", "note": "Đã lưu tên hiển thị mới.",
        })
        self.assertTrue(ctx.name_updated)

    def test_display_name_replaces_old_value_when_clear_button_leaves_it_visible(self):
        step06 = importlib.import_module("scripts.06_doi_ten_va_tieu_su")
        heading = {"text": "Name", "bounds": "[290,80][430,140]"}
        old = {"cls": "android.widget.EditText", "text": "zusername123", "bounds": "[35,216][684,300]"}
        clear = {"desc": "Clear text", "bounds": "[650,230][690,270]"}
        save = {"text": "Save", "bounds": "[600,80][696,140]"}
        session = Mock(device_spec={"resolution_width": "720", "resolution_height": "1520"})
        session.dump_nodes.side_effect = [
            [heading, old, clear],
            [heading, old, clear],
            [heading, {**old, "text": "Phùng Hưng"}, save],
            [{"text": "Edit profile"}, {"text": "Change photo"}],
        ]
        ctx = Mock()
        events = Mock()
        events.attach_mock(session.tap_node, "tap")
        events.attach_mock(ctx.human_pause, "pause")
        events.attach_mock(session.input_text, "input")
        with patch.object(step06, "generate_vietnamese_name", return_value="Phùng Hưng") as generate:
            events.attach_mock(generate, "generate")
            step06._update_display_name(ctx, session)

        self.assertEqual(
            [call[0] for call in events.mock_calls],
            ["tap", "pause", "generate", "input", "pause", "tap"],
        )
        session.input_text.assert_called_once_with("Phùng Hưng", node=old, clear=True)
        self.assertEqual(session.tap_node.call_args_list[-1].args, (save,))
        ctx.emit_fields.assert_called_once_with({
            "display_name": "Phùng Hưng", "completed_stage": "06_name", "note": "Đã lưu tên hiển thị mới.",
        })

    def test_tracker_preserves_confirmed_name_when_bio_save_fails(self):
        step06 = importlib.import_module("scripts.06_doi_ten_va_tieu_su")
        account = parse_accounts_text(USER_SAMPLE_ROW)[0][0]
        name_arrow = {"text": "Name"}
        add_bio = {"text": "Add a bio", "bounds": "[520,1000][660,1040]"}
        profile = [{"text": "Edit profile"}, {"text": "Change photo"}, add_bio]
        heading = {"text": "Name", "bounds": "[290,80][430,140]"}
        field = {"cls": "android.widget.EditText", "bounds": "[35,216][684,300]"}
        save = {"text": "Save", "bounds": "[600,80][696,140]"}
        confirm = {"text": "Confirm"}
        session = Mock(device_spec={"resolution_width": "720", "resolution_height": "1520"})
        session.dump_nodes.side_effect = [
            profile,
            [heading, field],
            [heading, {**field, "text": "Phùng Đạt"}, save],
            [{"text": "Set nickname?"}, confirm],
            profile,
            [],
            profile,
            [{"cls": "android.widget.EditText"}],
        ]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tracker = AutopostTracker(root)
            ctx = ActionContext(
                account=account, data_dir=root, profiles_root=root, mumu_session=session, logged_in=True,
                custom_display_name="Phùng Đạt", custom_bio="Bio mới", save_screenshots=False,
            )
            observed = []
            with (
                patch.object(step06, "open_android_edit_profile"),
                patch.object(step06, "find_profile_row_tap_target", return_value=(name_arrow, None)),
                patch.object(step06, "_clear_and_input_text"),
                patch.object(step06, "_save_android_subscreen", return_value=False),
                patch.object(step06.time, "sleep"),
                self.assertRaisesRegex(AutopostStepError, "Chưa xác nhận lưu tiểu sử mới"),
            ):
                run_account_pipeline(
                    ctx, action_modules=("06_doi_ten_va_tieu_su",), cleanup_module="",
                    tracker=tracker, sleep_fn=lambda _: None,
                    on_tracker_updated=lambda: observed.append(tracker.get(account.email)),
                )

            self.assertEqual([call.args[0] for call in session.tap_node.call_args_list], [
                name_arrow, save, confirm, add_bio,
            ])
            self.assertTrue(any(r["stage"] == "06_name_confirm" and r["status"] == "Đang chạy" for r in observed))
            workbook = openpyxl.load_workbook(tracker.excel_path, read_only=True, data_only=True)
            try:
                headers, values = list(workbook.active.values)
                row = dict(zip(headers, values))
                self.assertEqual(row["Giai đoạn cuối"], "06_bio_save")
                self.assertEqual(row["Hoàn thành đến"], "06_name")
                self.assertEqual(row["Trạng thái"], "Lỗi")
                self.assertEqual(row["Tên hiển thị mới"], "Phùng Đạt")
                self.assertIsNone(row["Tiểu sử mới"])
                self.assertIn("Chưa xác nhận lưu tiểu sử mới", row["Ghi chú chi tiết"])
            finally:
                workbook.close()

    def test_open_bio_taps_right_side_of_row_when_placeholder_is_not_exposed(self):
        step06 = importlib.import_module("scripts.06_doi_ten_va_tieu_su")
        session = Mock(device_spec={"resolution_width": "720", "resolution_height": "1280"})
        session.dump_nodes.side_effect = [
            [],
            [
                {"text": "Edit profile"}, {"text": "Change photo"},
                {"text": "Bio", "bounds": "[30,1000][80,1040]"},
                {"text": "Links", "bounds": "[30,1100][100,1150]"},
            ],
        ]

        with patch.object(step06.time, "sleep") as wait:
            step06._open_bio_editor(Mock(), session)

        wait.assert_called_once_with(1.0)
        session.tap_node.assert_not_called()
        session.tap.assert_called_once_with(590, 1020)

    def test_display_name_editor_rejects_username_editor(self):
        step06 = importlib.import_module("scripts.06_doi_ten_va_tieu_su")
        session = Mock(device_spec={"resolution_width": "720", "resolution_height": "1520"})
        session.dump_nodes.return_value = [
            {"text": "Username", "bounds": "[290,80][430,140]"},
            {"text": "Name", "bounds": "[35,170][135,195]"},
            {"text": "zusername123", "cls": "android.widget.EditText", "bounds": "[35,216][684,300]"},
        ]
        with self.assertRaisesRegex(AutopostStepError, "Không xác nhận được màn hình chỉnh Name"):
            step06._update_display_name(Mock(), session, "Trần Minh An")
        session.tap.assert_not_called()
        session.tap_node.assert_not_called()
        session.input_text.assert_not_called()

    def test_mumu_push_media_uses_canonical_path_and_mediastore_scan(self):
        ctrl = object.__new__(MuMuController)
        adb_calls = []

        class FakeProc:
            def __init__(self, returncode=0, stdout="", stderr=""):
                self.returncode = returncode
                self.stdout = stdout
                self.stderr = stderr

        # Case 1: scan_file không trả content:// ngay -> phải fallback content query + scan_volume + query lại
        query_count = 0

        def fake_adb(serial, *args, timeout=120):
            nonlocal query_count
            adb_calls.append((serial, args))
            if args[:4] == ("shell", "content", "call", "--uri") and "scan_file" in args:
                return FakeProc(0, stdout="Result: Bundle[{}]\n")
            if args[:4] == ("shell", "content", "query", "--uri"):
                query_count += 1
                if query_count >= 2:
                    return FakeProc(0, stdout="Row: 0 _id=42, _display_name=ap_test.jpg\n")
                return FakeProc(0, stdout="No result found.\n")
            return FakeProc(0, stdout="OK\n")

        ctrl._adb = fake_adb

        with tempfile.TemporaryDirectory() as tmp:
            img_path = Path(tmp) / "avatar.jpg"
            img_path.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg")
            with patch("autopost.browser.mumu_engine.time.sleep", return_value=None):
                remote_path = ctrl.push_media_to_vm(
                    "127.0.0.1:16576",
                    img_path,
                    remote_dir="/sdcard/DCIM/Autopost",
                    clear_first=True,
                )

        self.assertTrue(remote_path.startswith("/storage/emulated/0/DCIM/Autopost/ap_"))
        self.assertTrue(remote_path.endswith(".jpg"))
        self.assertIn(
            ("127.0.0.1:16576", ("shell", "rm", "-rf", "/storage/emulated/0/DCIM/Autopost")),
            adb_calls,
        )
        self.assertIn(
            ("127.0.0.1:16576", ("shell", "test", "-s", remote_path)),
            adb_calls,
        )
        self.assertIn(
            (
                "127.0.0.1:16576",
                (
                    "shell",
                    "content",
                    "call",
                    "--uri",
                    "content://media",
                    "--method",
                    "scan_file",
                    "--arg",
                    remote_path,
                ),
            ),
            adb_calls,
        )
        scan_volume_calls = [
            args
            for _, args in adb_calls
            if args[:4] == ("shell", "content", "call", "--uri") and "scan_volume" in args and "external_primary" in args
        ]
        # 1 lần từ clear_pushed_media + 1 lần fallback từ scan_media_file
        self.assertGreaterEqual(len(scan_volume_calls), 2)
        self.assertEqual(query_count, 2)

    def test_dismiss_popups_grants_allow_and_never_taps_dont_allow(self):
        step02 = importlib.import_module("scripts.02_vao_tiktok_va_dang_nhap")

        class FakeSession:
            def __init__(self):
                self.tapped = []

            def tap_node(self, node, **_kwargs):
                self.tapped.append(node["text"])
                return True

        dialogs = [
            (
                [
                    {"text": "Allow TikTok Studio to access photos and videos on this device?", "desc": "", "cls": "android.widget.TextView", "bounds": "[60,500][660,580]", "enabled": "true"},
                    {"text": "Allow", "desc": "", "cls": "android.widget.Button", "bounds": "[100,620][620,690]", "enabled": "true"},
                    {"text": "Don't allow", "desc": "", "cls": "android.widget.Button", "bounds": "[100,710][620,780]", "enabled": "true"},
                ],
                "Allow",
            ),
            (
                [
                    {"text": "Cho phép TikTok Studio truy cập ảnh và video?", "desc": "", "cls": "android.widget.TextView", "bounds": "[60,500][660,580]", "enabled": "true"},
                    {"text": "Cho phép", "desc": "", "cls": "android.widget.Button", "bounds": "[100,620][620,690]", "enabled": "true"},
                    {"text": "Không cho phép", "desc": "", "cls": "android.widget.Button", "bounds": "[100,710][620,780]", "enabled": "true"},
                ],
                "Cho phép",
            ),
            (
                [
                    {"text": "Allow all", "desc": "", "cls": "android.widget.Button", "bounds": "[100,620][620,690]", "enabled": "true"},
                    {"text": "Don't allow", "desc": "", "cls": "android.widget.Button", "bounds": "[100,710][620,780]", "enabled": "true"},
                ],
                "Allow all",
            ),
        ]

        for nodes, expected_tap in dialogs:
            sess = FakeSession()
            res = step02._dismiss_common_popups(sess, nodes, allow_welcome=False)
            self.assertEqual(res, expected_tap)
            self.assertEqual(sess.tapped, [expected_tap])
            self.assertNotIn("Don't allow", sess.tapped)
            self.assertNotIn("Không cho phép", sess.tapped)

    def test_step05_pushes_before_change_photo_and_falls_back_to_camera_circle(self):
        step05 = importlib.import_module("scripts.05_vao_profile_doi_avatar")
        valid, _ = parse_accounts_text(USER_SAMPLE_ROW)

        edit_profile_nodes = [
            {"text": "", "desc": "Back", "id": "com.ss.android.tt.creator:id/iv_back", "cls": "android.widget.ImageView", "bounds": "[24,72][96,144]", "clickable": "true", "enabled": "true"},
            {"text": "Edit profile", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[250,80][470,136]", "clickable": "false", "enabled": "true"},
            # Vòng tròn camera nằm ngay phía trên chữ Change photo
            {"text": "", "desc": "", "id": "com.ss.android.tt.creator:id/iv_camera_circle", "cls": "android.widget.ImageView", "bounds": "[270,180][450,360]", "clickable": "true", "enabled": "true"},
            {"text": "Change photo", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[250,380][470,430]", "clickable": "true", "enabled": "true"},
            {"text": "Name", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[36,520][140,575]", "clickable": "false", "enabled": "true"},
            {"text": "Username", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[36,610][200,665]", "clickable": "false", "enabled": "true"},
        ]
        bottom_sheet_nodes = edit_profile_nodes + [
            {"text": "Take photo", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[200,920][520,985]", "clickable": "true", "enabled": "true"},
            {"text": "Select from Gallery", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[180,1010][540,1075]", "clickable": "true", "enabled": "true"},
            {"text": "View photo", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[200,1100][520,1165]", "clickable": "true", "enabled": "true"},
        ]
        gallery_nodes = [
            {"text": "Recents", "desc": "", "id": "", "cls": "android.widget.TextView", "bounds": "[263,56][457,124]", "clickable": "true", "enabled": "true"},
            # Ô Camera trong gallery cần bị bỏ qua để chọn ảnh thật ngay sau đó
            {"text": "Camera", "desc": "Camera", "id": "com.ss.android.tt.creator:id/camera_tile", "cls": "android.widget.FrameLayout", "bounds": "[4,139][179,316]", "clickable": "true", "enabled": "true"},
            {"text": "", "desc": "Photo 1", "id": "com.ss.android.tt.creator:id/iv_thumb", "cls": "android.widget.ImageView", "bounds": "[183,139][358,316]", "clickable": "true", "enabled": "true"},
        ]
        crop_nodes = [
            {"text": "Save", "desc": "", "id": "com.ss.android.tt.creator:id/btn_save", "cls": "android.widget.TextView", "bounds": "[560,1180][690,1245]", "clickable": "true", "enabled": "true"},
        ]
        preview_nodes = [
            {"text": "Next (1)", "desc": "Next (1)", "cls": "android.widget.TextView", "bounds": "[536,1192][696,1264]", "enabled": "true"},
        ]
        save_story_nodes = [
            {"bounds": "[368,1152][688,1240]", "clickable": "true"},
            {"text": "Save & post", "bounds": "[454,1180][602,1212]"},
        ]
        save_only_nodes = [
            {"text": "Post this photo to Story", "bounds": "[32,1038][416,1084]"},
            {"text": "Save", "bounds": "[368,1152][688,1240]"},
        ]

        class FakeAvatarSession:
            def __init__(self):
                self.device_spec = {"resolution_width": "720", "resolution_height": "1520"}
                self.screen = "edit"
                self.events = []
                self.cleared = False

            def dump_nodes(self):
                if self.screen == "edit":
                    return edit_profile_nodes
                if self.screen == "sheet":
                    return bottom_sheet_nodes
                if self.screen == "gallery":
                    return gallery_nodes
                if self.screen == "preview":
                    return preview_nodes
                if self.screen == "save_story":
                    return save_story_nodes
                if self.screen == "save_only":
                    return save_only_nodes
                if self.screen == "uploading":
                    self.screen = "edit"
                    return [{"text": "Uploading..."}]
                return crop_nodes

            def push_media(self, local_file, *, clear_first=True):
                self.events.append(("push_media", Path(local_file).name, clear_first))
                return "/storage/emulated/0/DCIM/Autopost/ap_test.jpg"

            def rescan_media(self, remote_path):
                self.events.append(("rescan_media", remote_path))
                return True

            def clear_media(self):
                self.cleared = True
                self.events.append(("clear_media",))

            def tap_node(self, node, **_kw):
                label = node.get("text") or node.get("desc") or node.get("id") or node.get("bounds")
                self.events.append(("tap_node", label))
                # Bấm 'Change photo' lần đầu giả lập không mở sheet; bấm vòng tròn camera mới mở sheet
                if label == "com.ss.android.tt.creator:id/iv_camera_circle":
                    self.screen = "sheet"
                elif label == "Select from Gallery":
                    self.screen = "gallery"
                elif label == "Photo 1":
                    self.screen = "crop"
                elif label == "Save":
                    self.screen = "preview"
                elif label == "Next (1)":
                    self.screen = "save_only"
                elif label == "Post this photo to Story":
                    self.screen = "save_story"
                return True

            def tap(self, x, y):
                self.events.append(("tap", (x, y)))
                if self.screen == "save_story":
                    self.screen = "uploading"

            def screenshot(self, out_path):
                return None

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            av_dir = tmp_dir / "avatars"
            av_dir.mkdir()
            (av_dir / "anh-meme-55.jpg").write_bytes(b"\xff\xd8\xff\xe0fake-avatar")

            sess = FakeAvatarSession()
            ctx = ActionContext(
                account=valid[0],
                data_dir=tmp_dir,
                profiles_root=tmp_dir / "profiles",
                avatars_dir=av_dir,
                logged_in=True,
                mumu_session=sess,
                sleep_fn=lambda _s: sess.events.append(("pause", sess.screen)),
            )

            with patch.object(step05.time, "sleep", return_value=None):
                step05.run(ctx)

            self.assertTrue(ctx.avatar_updated)
            self.assertIsNotNone(ctx.chosen_avatar)
            self.assertEqual(ctx.chosen_avatar.name, "anh-meme-55.jpg")
            self.assertTrue(sess.cleared)

            # Phải push_media TRƯỚC khi tap Change photo / camera circle
            event_names = [ev[0] for ev in sess.events]
            push_idx = event_names.index("push_media")
            first_tap_idx = event_names.index("tap_node")
            self.assertLess(push_idx, first_tap_idx)
            self.assertIn(("tap_node", "Change photo"), sess.events)
            self.assertIn(("tap_node", "com.ss.android.tt.creator:id/iv_camera_circle"), sess.events)
            self.assertIn(("tap_node", "Select from Gallery"), sess.events)
            self.assertIn(("tap_node", "Photo 1"), sess.events)
            self.assertNotIn(("tap_node", "Camera"), sess.events)
            self.assertIn(("tap_node", "Save"), sess.events)
            self.assertEqual(
                sess.events[-7:],
                [
                    ("tap_node", "Next (1)"),
                    ("pause", "save_only"),
                    ("tap_node", "Post this photo to Story"),
                    ("pause", "save_story"),
                    ("tap", (616, 1228)),
                    ("pause", "uploading"),
                    ("clear_media",),
                ],
            )

    def test_step05_does_not_tap_plain_save_when_story_cannot_be_enabled(self):
        step05 = importlib.import_module("scripts.05_vao_profile_doi_avatar")
        session = Mock()
        session.dump_nodes.return_value = [{"text": "Save", "bounds": "[368,1152][688,1240]"}]
        with (
            patch.object(step05.time, "sleep"),
            patch.object(step05, "capture_step_screenshot"),
            self.assertRaisesRegex(AutopostStepError, "Không xác nhận được nút Save & post"),
        ):
            step05._save_avatar_after_next(Mock(), session, (616, 1228))
        session.tap.assert_not_called()
        session.tap_node.assert_not_called()

    def test_step05_stops_when_save_and_post_does_not_leave_crop_screen(self):
        step05 = importlib.import_module("scripts.05_vao_profile_doi_avatar")
        session = Mock()
        session.dump_nodes.return_value = [{"text": "Save & post", "bounds": "[368,1152][688,1240]"}]
        with (
            patch.object(step05.time, "sleep"),
            patch.object(step05, "capture_step_screenshot"),
            self.assertRaisesRegex(AutopostStepError, "chưa quay lại màn hình hồ sơ"),
        ):
            step05._save_avatar_after_next(Mock(), session, (616, 1228))
        session.tap.assert_called_once_with(616, 1228)

    def test_step05_confirms_story_dialog_once_before_returning_to_profile(self):
        step05 = importlib.import_module("scripts.05_vao_profile_doi_avatar")
        crop_save = {"text": "Save & post", "bounds": "[368,1152][688,1240]"}
        crop = [{"text": "Post this photo to Story"}, crop_save]
        confirm_save = {"text": "Save & post", "bounds": "[64,1320][656,1400]"}
        dialog = crop + [
            {"text": "Post this photo to Story"},
            {"text": "Your account is set to public."},
            confirm_save,
        ]
        edit = [{"text": "Edit profile"}, {"text": "Change photo"}]
        session = Mock()
        session.dump_nodes.side_effect = [crop, dialog[:-1], dialog, dialog, edit]
        ctx = Mock()

        with patch.object(step05.time, "sleep"):
            step05._save_avatar_after_next(ctx, session, (616, 1228))

        session.tap.assert_called_once_with(616, 1228)
        session.tap_node.assert_called_once_with(confirm_save)
        self.assertEqual(session.dump_nodes.call_count, 5)

    def test_step08_cleanup_after_error_preserves_failed_stage_and_tracker_status(self):
        import sys
        import types

        valid, _ = parse_accounts_text(USER_SAMPLE_ROW)

        class FakeController:
            def __init__(self):
                self.deleted = []

            def shutdown_and_delete_vm(self, vm_index, on_progress=None):
                self.deleted.append(str(vm_index))

            def shutdown_vm(self, vm_index, on_progress=None):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            tracker = AutopostTracker(tmp_dir)
            ctrl = FakeController()
            ctx = ActionContext(
                account=valid[0],
                data_dir=tmp_dir,
                profiles_root=tmp_dir / "profiles",
                mumu_controller=ctrl,
                template_vm_index="0",
                delete_vm_after=True,
                vm_index="6",
                mumu_session=None,
            )

            fake_fail = types.ModuleType("scripts._fake_fail_05")
            fake_fail.ACTION_NAME = "05_vao_profile_doi_avatar"

            def _run_fail(c):
                c.emit_stage("05_vao_profile_doi_avatar", "Đang đổi Avatar")
                raise RuntimeError("Không tìm thấy ảnh đại diện trong thư viện MuMuPlayer.")

            fake_fail.run = _run_fail
            sys.modules["scripts._fake_fail_05"] = fake_fail
            try:
                with self.assertRaises(RuntimeError):
                    run_account_pipeline(
                        ctx,
                        action_modules=("_fake_fail_05",),
                        cleanup_module="08_dong_shardx_va_luu_ket_qua",
                        tracker=tracker,
                        sleep_fn=lambda _s: None,
                    )
            finally:
                sys.modules.pop("scripts._fake_fail_05", None)

            self.assertTrue(ctx.had_error)
            self.assertEqual(ctx.last_stage, "05_vao_profile_doi_avatar")
            self.assertEqual(ctrl.deleted, ["6"])
            rec = tracker.get(valid[0].email)
            self.assertIsNotNone(rec)
            self.assertEqual(rec["status"], "Lỗi")
            self.assertEqual(rec["stage"], "05_vao_profile_doi_avatar")


if __name__ == "__main__":
    unittest.main()
