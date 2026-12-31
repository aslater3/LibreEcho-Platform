use mdns_sd::{IfKind, ServiceDaemon, ServiceInfo};
use std::{
    fs,
    net::{SocketAddr, TcpStream},
    path::Path,
    thread,
    time::Duration,
};
fn ready() -> bool {
    Path::new("/data/libreecho/config/runtime.json.setup-complete").is_file()
        && fs::read_to_string("/sys/class/net/wlan0/carrier")
            .unwrap_or_default()
            .trim()
            == "1"
        && TcpStream::connect_timeout(
            &SocketAddr::from(([127, 0, 0, 1], 8080)),
            Duration::from_secs(1),
        )
        .is_ok()
}
fn hostname() -> String {
    let s = fs::read_to_string("/proc/sys/kernel/hostname").unwrap_or_default();
    let n = s.trim();
    if n.len() > 0
        && n.len() <= 50
        && n != "localhost"
        && !n.starts_with('-')
        && !n.ends_with('-')
        && n.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-')
    {
        n.to_owned()
    } else {
        "libreecho-octave".to_owned()
    }
}
fn main() -> Result<(), Box<dyn std::error::Error>> {
    while !ready() {
        thread::sleep(Duration::from_secs(5));
    }
    let name = hostname();
    let daemon = ServiceDaemon::new()?;
    let wlan = IfKind::Name("wlan0".into());
    daemon.disable_interface(IfKind::All)?;
    daemon.enable_interface(wlan.clone())?;
    daemon.disable_interface(IfKind::IPv6)?;
    let props = [("path", "/")];
    let mut info = ServiceInfo::new(
        "_http._tcp.local.",
        &format!("LibreEcho {name}"),
        &format!("{name}.local."),
        "",
        8080,
        &props[..],
    )?
    .enable_addr_auto();
    info.set_interfaces(vec![wlan]);
    let fullname = info.get_fullname().to_owned();
    daemon.register(info)?;
    loop {
        thread::sleep(Duration::from_secs(20));
        if !ready() || hostname() != name {
            break;
        }
    }
    let _ = daemon
        .unregister(&fullname)?
        .recv_timeout(Duration::from_secs(2));
    thread::sleep(Duration::from_secs(1));
    let _ = daemon.shutdown()?;
    Ok(())
}