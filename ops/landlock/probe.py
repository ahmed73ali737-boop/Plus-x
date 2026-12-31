"""Run as the application uid inside the offline guest, with no injected secrets."""
from io import BytesIO
import json
import os
import platform

from PIL import Image, PngImagePlugin

from app.application.self_certificate_assets import validate_upload
from app.application.self_certificate_probe import probe
from app.domain import DomainError
from tools.production_gate import evaluate_production_config


def require(condition, name):
    if not condition:
        raise RuntimeError(name)


def render_arabic():
    """Verify actual text pixels from a fresh isolated renderer and private store."""
    from app.application import self_certificate_branding as brand
    from app.application import self_certificate_executor as executor
    from app.application import self_certificate_rendering as renderer
    from app.application.self_certificate_storage import CertificateStore
    from app.application.self_certificate_worker import render_isolated
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(prefix="render-") as folder:
        store = CertificateStore(folder)
        size = (1200, 800)
        source = BytesIO()
        Image.new("RGB", size, "white").save(source, format="PNG")
        background = {**store.put(source.getvalue()), "kind": "background", "id": "fixture",
                      "owner_account_id": "synthetic"}
        profile = brand.system_profile(*size)
        config, fonts = renderer.validate_config(renderer.default_config(*size), *size, False, profile)
        revision = dict(schema_version=2, renderer_version=renderer.VERSION, config=config,
                        font_manifest=fonts, branding_manifest=profile)
        name = "مشارك تجريبي"
        layout = renderer.fit_name(name, config, fonts, profile)
        require(layout["name_printed"] == name, "ARABIC_LAYOUT")
        try:
            image = render_isolated(store, revision, background, None, layout)
        finally:
            executor.shutdown(store.root)
        with Image.open(BytesIO(image), formats=("PNG",)) as output:
            rect = config["name_rect"]
            x, y = rect["x"], rect["y"]
            area = output.crop((x, y, x + rect["width"], y + rect["height"]))
            require(output.size == size and output.format == "PNG" and
                    area.convert("L").getextrema()[0] < 100, "ARABIC_PIXELS")
        print(json.dumps({"arabic_render": "verified", "dimensions": size, "executor": "supervisor"}))


def main():
    require(os.getuid() == os.getgid() == 10001 and not os.getgroups(), "GUEST_USER")
    result = probe()
    print(json.dumps({"kernel": platform.release(), "uid": os.getuid(), "sandbox": result}))
    require(result["status"] == "verified", "CONFINEMENT")
    os.environ["PX_SELF_CERTIFICATES_ADMIN"] = "true"
    gate = evaluate_production_config()
    require(gate["checks"]["certificate_isolation"] and gate["status"] == "fail", "INSUFFICIENT_APPROVAL")
    source = Image.new("RGB", (72, 36), "#176049")
    stamp = BytesIO()
    private = PngImagePlugin.PngInfo()
    private.add_text("Private", "eventna-fixture")
    source.save(stamp, format="PNG", pnginfo=private)
    normalized, meta = validate_upload(stamp.getvalue(), "stamp")
    with Image.open(BytesIO(normalized), formats=("PNG",)) as clean:
        require(clean.size == source.size and "Private" not in clean.info and
                meta["source_kind"] == "png" and clean.getpixel((0, 0)) == (23, 96, 73), "STAMP")
    pdf = BytesIO()
    source.save(pdf, format="PDF")
    background, meta = validate_upload(pdf.getvalue(), "background")
    require(meta["source_kind"] == "pdf" and meta["source_metadata"]["page_count"] == 1
            and background.startswith((b"\x89PNG", b"\xff\xd8")), "BACKGROUND")
    try:
        validate_upload(b"invalid", "stamp")
    except DomainError as error:
        require(error.code == "IMAGE_DECODE_FAILED", "INVALID_FILE_RESPONSE")
    else:
        raise RuntimeError("INVALID_FILE_ACCEPTED")
    render_arabic()
    print(json.dumps({"png_metadata_removed": True, "pdf_normalized": True,
                      "invalid_rejected": True, "production_without_approvals": "blocked"}))


if __name__ == "__main__":
    main()
