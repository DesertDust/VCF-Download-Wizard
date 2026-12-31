import subprocess

import pytest

from app.depot_web import DepotWebConfig, DepotWebError, render_nginx_conf, render_setup_script


def cfg(**kw):
    base = dict(server_name="depot.lab.local", ip="10.60.7.247", depot_root="/var/www/vcf-depot",
                mode="https-basic", username="vcfdepot", owner="ubuntu")
    base.update(kw)
    return DepotWebConfig(**base)


def test_https_basic_protects_comp_and_metadata_only():
    conf = render_nginx_conf(cfg())
    assert "listen 443 ssl" in conf
    assert "ssl_protocols TLSv1.2 TLSv1.3" in conf
    assert "root /var/www/vcf-depot;" in conf
    assert "location /PROD/COMP/" in conf and "location /PROD/metadata/" in conf
    assert "location /PROD/vsan/hcl/" in conf and "auth_basic off" in conf
    assert "auth_basic_user_file /etc/nginx/vcf-depot/htpasswd" in conf


def test_http_mode_has_no_tls_or_auth():
    conf = render_nginx_conf(cfg(mode="http"))
    assert "listen 80" in conf and "ssl_certificate" not in conf and "auth_basic_user_file" not in conf


def test_https_noauth_mode():
    conf = render_nginx_conf(cfg(mode="https"))
    assert "listen 443 ssl" in conf and "auth_basic_user_file" not in conf


@pytest.mark.parametrize("field,value", [
    ("server_name", "bad name;rm"), ("depot_root", "relative/path"), ("depot_root", "/x;y"),
    ("username", "a b"), ("mode", "ftp"), ("ip", "999.1.1.1"), ("owner", "x y"), ("owner", "a\\b"),
])
def test_validation(field, value):
    with pytest.raises(DepotWebError):
        render_setup_script(cfg(**{field: value}), secret_dir="/tmp/s")


def test_script_is_valid_bash_and_keeps_password_out(tmp_path):
    script = render_setup_script(cfg(), secret_dir="/home/ubuntu/.vcf-wizzard/tmp/abc")
    p = tmp_path / "s.sh"
    p.write_text(script)
    subprocess.run(["bash", "-n", str(p)], check=True)
    assert "openssl passwd -6 -stdin" in script
    assert "/home/ubuntu/.vcf-wizzard/tmp/abc/basic-auth-password" in script
    assert "subjectAltName" in script and "IP:10.60.7.247" in script and "DNS:depot.lab.local" in script
    assert "nginx -t" in script


def test_custom_cert_mode_uses_uploaded_files(tmp_path):
    script = render_setup_script(cfg(custom_cert=True), secret_dir="/s")
    assert "/s/server.crt" in script and "/s/server.key" in script
    assert "req -x509" not in script
