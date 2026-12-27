use crate::gateway::GatewayManager;

pub fn is_allowed_navigation(url: &tauri::Url, gateway: &GatewayManager) -> bool {
    is_allowed_navigation_for_port(url, gateway.connection().map(|conn| conn.port))
}

pub fn is_allowed_navigation_for_port(url: &tauri::Url, gateway_port: Option<u16>) -> bool {
    if url.as_str() == "about:blank" || url.scheme() == "tauri" {
        return true;
    }
    if matches!(url.scheme(), "http" | "https") && url.host_str() == Some("tauri.localhost") {
        return true;
    }
    if let Some(port) = gateway_port {
        if url.scheme() == "http"
            && url.host_str() == Some("127.0.0.1")
            && url.port_or_known_default() == Some(port)
        {
            return true;
        }
    }
    false
}

#[cfg(test)]
mod tests {
    use super::is_allowed_navigation_for_port;

    fn url(value: &str) -> tauri::Url {
        tauri::Url::parse(value).unwrap()
    }

    #[test]
    fn navigation_allows_only_the_active_gateway_port_and_tauri_surfaces() {
        assert!(is_allowed_navigation_for_port(
            &url("http://127.0.0.1:18432/?desktop_handoff=1"),
            Some(18432)
        ));
        assert!(!is_allowed_navigation_for_port(
            &url("http://127.0.0.1:18433/"),
            Some(18432)
        ));
        assert!(!is_allowed_navigation_for_port(
            &url("http://localhost:18432/"),
            Some(18432)
        ));
        assert!(!is_allowed_navigation_for_port(
            &url("https://example.com/"),
            Some(18432)
        ));
        assert!(is_allowed_navigation_for_port(&url("about:blank"), None));
        assert!(is_allowed_navigation_for_port(
            &url("tauri://localhost/index.html"),
            None
        ));
        assert!(is_allowed_navigation_for_port(
            &url("http://tauri.localhost/"),
            None
        ));
    }
}
