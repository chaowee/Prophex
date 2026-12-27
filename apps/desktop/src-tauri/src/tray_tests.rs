use super::{
    TraySnapshot, TraySummaryCopy, TraySummaryMenuCopy, TraySummaryNotificationCopy,
    UnreadAlertBrief,
};
use crate::desktop_copy::{format_template, text, Language};
use crate::desktop_error::ErrorPayload;

fn summary_copy(language: Language) -> TraySummaryCopy {
    TraySummaryCopy {
        tooltip_starting: text(language, "tray.tooltip.starting").to_string(),
        tooltip_idle: text(language, "tray.tooltip.idle").to_string(),
        tooltip_unread: text(language, "tray.tooltip.unread").to_string(),
        tooltip_armed: text(language, "tray.tooltip.armed").to_string(),
        status_starting: text(language, "tray.status.starting").to_string(),
        status_unread: text(language, "tray.status.unread").to_string(),
        status_no_armed: text(language, "tray.status.no_armed").to_string(),
        status_monitoring: text(language, "tray.status.monitoring").to_string(),
        status_waiting: text(language, "tray.status.waiting").to_string(),
        menu: TraySummaryMenuCopy {
            open: text(language, "tray.menu.open").to_string(),
            sound_on: text(language, "tray.menu.sound_on").to_string(),
            sound_off: text(language, "tray.menu.sound_off").to_string(),
            open_data: text(language, "tray.menu.open_data").to_string(),
            quit: text(language, "tray.menu.quit").to_string(),
            latest: text(language, "tray.menu.latest").to_string(),
            ack_all: text(language, "tray.menu.ack_all").to_string(),
        },
        notifications: TraySummaryNotificationCopy {
            alert_title: text(language, "notification.alert.title").to_string(),
            alert_offline_title: text(language, "notification.alert_offline.title").to_string(),
            alert_body: text(language, "notification.alert.body").to_string(),
            offline_title: text(language, "notification.offline.title").to_string(),
            offline_body: text(language, "notification.offline.body").to_string(),
            tray_title: text(language, "notification.tray.title").to_string(),
            tray_body: text(language, "notification.tray.body").to_string(),
            watchdog_title: text(language, "notification.watchdog.title").to_string(),
            watchdog_body: text(language, "notification.watchdog.body").to_string(),
        },
    }
}

fn ready_snapshot(language: Language) -> TraySnapshot {
    TraySnapshot {
        language: language.code().to_string(),
        ready: true,
        stream_connected: true,
        armed_count: 3,
        unread_count: 2,
        sound_muted: false,
        latest_unread: None,
        copy: Some(summary_copy(language)),
    }
}

#[test]
fn ready_snapshot_renders_tray_copy_from_summary_templates() {
    for language in [Language::ZhCn, Language::EnUs] {
        let snap = ready_snapshot(language);
        assert_eq!(
            snap.tooltip_text(),
            format_template(
                text(language, "tray.tooltip.unread"),
                &[("unread", "2".to_string()), ("armed", "3".to_string())]
            )
        );
        assert_eq!(
            snap.status_line(),
            format_template(
                text(language, "tray.status.unread"),
                &[("unread", "2".to_string()), ("armed", "3".to_string())]
            )
        );
        assert_eq!(snap.open_label(), text(language, "tray.menu.open"));
        assert_eq!(snap.sound_label(), text(language, "tray.menu.sound_on"));
        assert_eq!(
            snap.open_data_label(),
            text(language, "tray.menu.open_data")
        );
        assert_eq!(snap.quit_label(), text(language, "tray.menu.quit"));
        assert_eq!(snap.ack_all_label(), text(language, "tray.menu.ack_all"));
        let latest = UnreadAlertBrief {
            alert_id: "a1".to_string(),
            symbol: "BTCUSDT".to_string(),
            label: "Resistance".to_string(),
            price: "90000".to_string(),
        };
        assert_eq!(
            snap.latest_label(&latest),
            format_template(
                text(language, "tray.menu.latest"),
                &[
                    ("symbol", "BTCUSDT".to_string()),
                    ("price", "90000".to_string())
                ]
            )
        );
        assert_eq!(
            snap.alert_notification("BTCUSDT", "Resistance", "90000", false),
            (
                format_template(
                    text(language, "notification.alert.title"),
                    &[("symbol", "BTCUSDT".to_string())]
                ),
                format_template(
                    text(language, "notification.alert.body"),
                    &[
                        ("label", "Resistance".to_string()),
                        ("price", "90000".to_string())
                    ]
                )
            )
        );
        assert_eq!(
            snap.alert_notification("BTCUSDT", "Resistance", "90000", true)
                .0,
            format_template(
                text(language, "notification.alert_offline.title"),
                &[("symbol", "BTCUSDT".to_string())]
            )
        );
        assert_eq!(
            snap.offline_summary_notification(4),
            (
                text(language, "notification.offline.title").to_string(),
                format_template(
                    text(language, "notification.offline.body"),
                    &[("count", "4".to_string())]
                )
            )
        );
        assert_eq!(
            snap.tray_background_notification(),
            (
                text(language, "notification.tray.title").to_string(),
                text(language, "notification.tray.body").to_string()
            )
        );
    }
}

#[test]
fn mark_not_ready_clears_stale_counts_and_latest_alert() {
    let mut snap = ready_snapshot(Language::ZhCn);
    snap.latest_unread = Some(UnreadAlertBrief {
        alert_id: "a1".to_string(),
        symbol: "BTCUSDT".to_string(),
        label: "Resistance".to_string(),
        price: "90000".to_string(),
    });
    snap.mark_not_ready();
    assert!(!snap.ready);
    assert!(!snap.stream_connected);
    assert_eq!(snap.armed_count, 0);
    assert_eq!(snap.unread_count, 0);
    assert!(snap.latest_unread.is_none());
    assert!(snap.copy.is_none());
}

#[test]
fn not_ready_snapshot_uses_dictionary_startup_copy_and_ignores_summary() {
    let mut snap = ready_snapshot(Language::EnUs);
    snap.mark_not_ready();
    snap.unread_count = 1;
    let reason = ErrorPayload::new("error.exit_code").with_text("exit_code", "7");
    assert_eq!(
        snap.tooltip_text(),
        text(Language::EnUs, "tray.tooltip.starting")
    );
    assert_eq!(
        snap.status_line(),
        text(Language::EnUs, "tray.status.starting")
    );
    assert_eq!(snap.open_label(), text(Language::EnUs, "tray.menu.open"));
    assert_eq!(
        snap.watchdog_notification(&reason),
        (
            text(Language::EnUs, "notification.watchdog.title").to_string(),
            format_template(
                text(Language::EnUs, "notification.watchdog.body"),
                &[(
                    "reason",
                    crate::desktop_copy::render_error(Language::EnUs, &reason)
                )]
            )
        )
    );
}

#[test]
fn ready_snapshot_without_summary_copy_falls_back_to_generated_dictionary() {
    let mut snap = ready_snapshot(Language::ZhCn);
    snap.copy = None;
    assert_eq!(
        snap.tooltip_text(),
        format_template(
            text(Language::ZhCn, "tray.tooltip.unread"),
            &[("unread", "2".to_string()), ("armed", "3".to_string())]
        )
    );
    assert_eq!(
        snap.status_line(),
        format_template(
            text(Language::ZhCn, "tray.status.unread"),
            &[("unread", "2".to_string()), ("armed", "3".to_string())]
        )
    );
}

#[test]
fn ready_snapshot_prefers_gateway_summary_copy_over_dictionary() {
    let language = Language::EnUs;
    let mut copy = summary_copy(language);
    copy.tooltip_unread = format!("{}!", text(language, "tray.tooltip.unread"));
    copy.menu.open = format!("{}!", text(language, "tray.menu.open"));
    copy.notifications.alert_title = format!("{}!", text(language, "notification.alert.title"));
    let snap = TraySnapshot {
        copy: Some(copy),
        ..ready_snapshot(language)
    };
    assert!(snap.tooltip_text().ends_with('!'));
    assert!(snap.open_label().ends_with('!'));
    let title = snap
        .alert_notification("BTCUSDT", "Resistance", "90000", false)
        .0;
    assert!(title.ends_with('!'));
}
