from tester.TestConfig import TestConfig as Config
from tester.TestReport import TestReport as Report
from tester.TestResults.PassFailTestResult import PassFailTestResult
from tester.TestResults.Numeric2dTestResult import Numeric2dTestResult
from tester.TestRun import TestRun as Run


def test_generate_pdf_returns_valid_pdf_document():
    run = Run(
        tester={"name": "Tester", "version": "1.0"},
        dut={"name": "DUT", "description": "", "product_id": "P1", "image": ""},
        program={"name": "Program", "description": "", "attr": {"mode": "production"}},
    )
    run.serial_number = "SN-001"
    run.config_hash = "abc123"
    run.start()
    result = PassFailTestResult(
        Config(name="Functional test", attr={}, tolerance={}),
        True,
        suite="Functional",
    )
    run.append_result(result)
    run.end()

    pdf = Report(run).generate_pdf()

    assert pdf.startswith(b"%PDF-")
    assert len(pdf) > 1000
    assert b"BitstreamVeraSans" in pdf


def test_reports_say_no_calibration_required_when_tester_has_none():
    import pytest
    pymupdf = pytest.importorskip("pymupdf")
    run = Run(tester={"name": "Tester", "version": "1.0"},
              dut={"name": "DUT", "description": "", "product_id": "P1", "image": ""},
              program={"name": "Program", "description": ""})
    run.start()
    run.end()
    assert run.calibrations == {}

    html = Report(run)._generate_html_string(None)
    assert "Calibration and Self-test" in html and "No Calibration Required" in html
    pdf = pymupdf.open(stream=Report(run).generate_pdf(), filetype="pdf")
    assert "No Calibration Required" in " ".join(p.get_text() for p in pdf)


def test_pdf_header_draws_svg_company_logo(tmp_path):
    import pytest
    pymupdf = pytest.importorskip("pymupdf")
    from tester.TesterConfig import TesterConfig

    logo = tmp_path / "logo.svg"
    logo.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="50">'
                    '<rect width="200" height="50" fill="#ff0000"/></svg>', encoding="utf-8")
    cfg = TesterConfig(db_config=":memory:", station_config_file="station.json", duts_file="duts.json",
                       company_logo=str(logo))
    run = Run(tester={"name": "Tester", "version": "1.0"},
              dut={"name": "DUT", "description": "", "product_id": "P1", "image": ""},
              program={"name": "Program", "description": ""})
    run.start()
    run.end()

    page = pymupdf.open(stream=Report(run, config=cfg).generate_pdf(), filetype="pdf")[0]
    red = [d["rect"] for d in page.get_drawings() if d.get("fill") == (1.0, 0.0, 0.0)]
    assert red, "SVG logo not drawn"
    # scaled into the 38 x 9.5 mm header box, keeping its 4:1 aspect ratio
    assert abs(red[0].width / red[0].height - 4.0) < 0.05 and red[0].height <= 9.5 / 25.4 * 72 + 0.5


def test_html_embeds_the_same_vera_font_family_as_pdf():
    css = Report._get_css()

    assert "font-family:'Vera Sans'" in css
    assert css.count("data:font/ttf;base64,") == 2


def test_html_defaults_to_light_theme_with_toggle():
    run = Run(
        tester={"name": "Tester", "version": "1.0"},
        dut={"name": "DUT", "description": "", "product_id": "P1", "image": ""},
        program={"name": "Program", "description": "", "attr": {}},
    )
    run.start()
    run.append_result(Numeric2dTestResult(
        Config(name="Voltage sweep", attr={}, tolerance={"min": 0.0, "max": 2.0}, unit="V", x_unit="s"),
        {"x": [0, 1, 2], "y": [0.5, 1.0, 1.5]},
        suite="Sweep",
    ))
    run.end()

    html = Report(run).generate()

    assert '<html lang="en" data-theme="light">' in html
    assert 'id="theme-toggle"' in html
    assert 'html[data-theme="dark"]' in html
    assert 'window.toggleReportTheme' in html
    assert '"paper_bgcolor": "#161b2e"' in html


def test_pdf_dut_image_preserves_aspect_ratio():
    image = Report._pdf_image(Report.DUT_IMAGE_PATH, max_width=72, max_height=72)

    assert image is not None
    assert image.drawWidth == image.drawHeight == 72


def test_pdf_dut_image_ignores_missing_file():
    assert Report._pdf_image("missing-dut-image.png", 72, 72) is None


def test_pdf_display_value_formats_measurements_concisely():
    assert Report._pdf_display_value("3.2775975168935814") == "3.2776"
    assert Report._pdf_display_value(121.40080803951177) == "121.401"
    assert Report._pdf_display_value("2.1.4") == "2.1.4"
    assert Report._pdf_display_value("") == ""


def test_pdf_safe_text_removes_orphan_leading_combining_mark():
    assert Report._pdf_safe_text("\u05b2°C") == "°C"
    assert Report._pdf_safe_text("café") == "café"


def test_generate_pdf_includes_numeric2d_plot():
    run = Run(
        tester={"name": "Tester", "version": "1.0"},
        dut={"name": "DUT", "description": "", "product_id": "P1", "image": ""},
        program={"name": "Program", "description": "", "attr": {}},
    )
    run.start()
    result = Numeric2dTestResult(
        Config(
            name="Voltage sweep",
            attr={},
            tolerance={"min": 0.0, "max": 2.0},
            unit="V",
            x_unit="s",
        ),
        {"x": [0, 1, 2], "y": [0.5, 1.0, 1.5]},
        suite="Sweep",
    )
    run.append_result(result)
    run.end()

    drawing = Report._pdf_plot_drawing(result.plot_data, result.result.name)
    pdf = Report(run).generate_pdf()

    assert len(drawing.contents) > 20
    assert pdf.startswith(b"%PDF-")
    assert len(pdf) > 3000

def test_report_css_braces_are_balanced_so_light_theme_variables_apply():
    # A stray "}" after the embedded @font-face rules made browsers drop the light
    # theme's :root variables (white-on-white report in light mode).
    css = Report._get_css()
    depth = 0
    for ch in css:
        depth += {"{": 1, "}": -1}.get(ch, 0)
        assert depth >= 0
    assert depth == 0
    assert ":root{" in css


def test_pdf_cover_fits_on_page_one_and_results_start_on_page_two():
    import re
    import zlib
    from tester.TesterConfig import TesterConfig

    cfg = TesterConfig(
        db_config=":memory:",
        station_config_file="station.json",
        duts_file="duts.json",
        name="PCM Board Tester",
        version="1.3.0",
        company_name="UVision Air Ltd.",
        tester_part_number="ADR-XXX-XXX",
        tester_revision="1.0",
        tester_sw_name="PCM Board Tester",
        tester_sw_part_number="SWR-XXX-XXX",
        tester_sw_revision="1.3.0",
        config_name="PCM PBA-090-019 Test Configuration",
        config_part_number="CFG-090-019",
        config_revision="1.0",
        report_form_version="1.0",
        corporate_classification="Confidential",
        security_classification="Unclassified",
        report_footer=(
            "The information contained in this document is proprietary of UVision Air Ltd. "
            "and is strictly confidential. Copyright © UVision Air Ltd. All rights reserved."
        ),
    )
    run = Run(
        tester={"name": "PCM Board Tester", "version": "1.3.0"},
        dut={"name": "PCM PBA-090-019", "description": "H90 LM Power Supply Board", "product_id": "PBA-090-019", "image": ""},
        program={"name": "ATP", "description": "Complete PBA-090-019 board acceptance sequence", "attr": {"ambient_c": 25.0}},
    )
    run.serial_number = "SN-00123"
    run.operator = "admin"
    run.station_id = "BENCH-01"
    run.hostname = "BENCH-01"
    run.config_hash = "a" * 64
    run.station_config_hash = "b" * 64
    run.lock_status = "unlocked"
    run.metadata = {"psu_port": "COM21", "debugger": "jlink"}
    run.start()
    run.append_result(PassFailTestResult(
        Config(name="Ensure Bootloader & Boardtest Firmware", attr={}, tolerance={}),
        True,
        suite="Flash Boardtest",
    ))
    run.end()

    pdf_bytes = Report(run, config=cfg).generate_pdf()
    page_count_match = re.search(rb"/Count\s+(\d+)\s*/Kids\b[^>]*?/Type\s*/Pages\b", pdf_bytes, re.S)
    assert page_count_match is not None
    # Because an explicit PageBreak separates cover/station info from Detailed Test Results,
    # a 2-page PDF guarantees all tester/station/DUT/program info fit on Page 1 and results start on Page 2.
    assert int(page_count_match.group(1)) == 2

    # Verify A4 Portrait MediaBox (width < height: ~595 x 842 pt)
    mediabox = re.search(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)\s*\]", pdf_bytes)
    assert mediabox is not None
    assert float(mediabox.group(1)) < float(mediabox.group(2))

    # Verify HTML report groups results by suite header rows without a Suite column,
    # and includes the deduced suite result badge on the suite header row
    html = Report(run, config=cfg).generate()
    assert 'class="suite-group-row"' in html
    assert ">Flash Boardtest<" in html
    assert "<th>Suite</th>" not in html
    assert Report._deduce_suite_result(["PASS", "FAIL"]) == "FAIL"
    assert Report._deduce_suite_result(["PASS", "ABORTED", "FAIL"]) == "ABORTED"
    assert Report._deduce_suite_result(["PASS", "SKIPPED"]) == "PASS"
    assert Report._deduce_suite_result(["SKIPPED", "SKIPPED"]) == "SKIPPED"

    try:
        import pymupdf  # optional locally; installed in CI
    except ImportError:
        return
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        assert len(doc) == 2
        page1_text = doc[0].get_text()
        page2_text = doc[1].get_text()
        assert "DEVICE UNDER TEST" in page1_text
        assert "TEST PROGRAM" in page1_text
        assert "TEST STATION" in page1_text
        assert "Detailed Test Results" not in page1_text
        assert "Detailed Test Results" in page2_text
    finally:
        doc.close()
