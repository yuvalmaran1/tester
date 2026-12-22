import os
import uuid
import io
import zipfile
from .TestResult import TestResult
from .TestResultFactory import TestResultFactory
from datetime import datetime

class TestRun:
    def __init__(self, tester: dict, dut: dict, program: dict) -> None:
        self.tester = tester.get('name', '')
        self.tester_ver = tester.get('version', '')
        self.dut = dut.get('name', '')
        self.dut_desc = dut.get('description', '')
        self.dut_product_id = dut.get('part_number') or dut.get('product_id', '')
        self.dut_image = dut.get('image','')
        self.program = program.get('name','')
        self.program_desc = program.get('description', '')
        self.program_attr = program.get('attr', {})  # Store program attributes
        self.run_kind = program.get('kind') or 'production'  # production | calibration | self_test | verification
        self.start_date: datetime = None
        self.end_date: datetime = None
        self.result = TestResult.TestEval.UNKNOWN
        self.test_results = []
        self.run_id = None
        self.log = []
        self.attachment = io.BytesIO()
        self.attachments_exist = False
        self.program_modified = False  # Boolean flag indicating if program was modified
        self.operator = ''            # Username of the operator who started the run
        self.serial_number = ''       # unit serial number entered before the run
        self.config_hash = ''         # SHA-256 of duts.json at run time
        self.station_config_hash = '' # SHA-256 of station.json at run time
        self.station_id = ''          # station.json station_id, or the hostname when unset
        self.hostname = ''
        self.framework_version = ''   # installed version of the tester package
        self.python_version = ''
        self.os = ''
        self.metadata = {}            # free-form, JSON-serializable data recorded via RunMetadata
        self.abort_reason = ''        # why the run stopped early ('' when it ran to completion)
        self.aborted_by = ''          # operator who pressed Stop
        self.lock_status = ''         # 'locked' | 'unlocked' | 'drifted' ('' for legacy runs)
        self.lock_details = {}        # locked_by, locked_at, note, deviations
        self.calibrations = {}        # {'items': [...], 'invalid': bool, 'override': {...}|None}
        self.software = {}            # release check at run start: state, version, release_hash, deviations
        self.reference = {}           # reference unit used by a verification run: serial_number, name, checks
        self.run_uuid = ''            # globally unique id, set at start; stable across local and upstream DBs
        self.started_at = ''          # start time, ISO 8601 with the station's UTC offset
        self.ended_at = ''            # end time, ISO 8601 with the station's UTC offset

    @staticmethod
    def parse_db_date(text) -> datetime | None:
        """A stored ``start_date`` / ``end_date``; None while the run has not ended ('None', '', NULL)."""
        if isinstance(text, datetime):
            return text
        try:
            return datetime.fromisoformat(str(text)) if text else None
        except ValueError:
            return None

    @staticmethod
    def iso_local(dt: datetime) -> str:
        """*dt* (naive local time) as ISO 8601 with the station's UTC offset at that moment."""
        return dt.astimezone().isoformat(timespec='microseconds') if dt else ''

    def start(self):
        self.start_date = datetime.now(tz=None)
        self.started_at = self.iso_local(self.start_date)
        if not self.run_uuid:
            self.run_uuid = str(uuid.uuid4())

    def end(self):
        self.end_date = datetime.now(tz=None)
        self.ended_at = self.iso_local(self.end_date)
        self.evaluate()

    def append_result(self, result: TestResult):
        self.test_results.append(result)

    def attachment_exists(self):
        return self.attachments_exist

    def get_attachment(self) -> bytes:
        return self.attachment.getvalue()

    def append_attachment_file(self, file_path: str):
        zipfile_mode = 'a' if self.attachments_exist else 'w'
        with open(file_path, 'rb') as file:
            file_data = file.read()
            with zipfile.ZipFile(self.attachment, zipfile_mode, zipfile.ZIP_LZMA) as zip_obj:
                zip_info = zipfile.ZipInfo(os.path.basename(file_path))
                zip_obj.writestr(zip_info, file_data, zipfile.ZIP_LZMA)
        self.attachments_exist = True

    def append_attachment_buffer(self, data, file_name: str):
        zipfile_mode = 'a' if self.attachments_exist else 'w'
        with zipfile.ZipFile(self.attachment, zipfile_mode, zipfile.ZIP_LZMA) as zip_obj:
            zip_obj.writestr(file_name, data, zipfile.ZIP_LZMA)
        self.attachments_exist = True

    def evaluate(self):
        res_counter = {i: 0 for i in TestResult.TestEval}
        for res in self.test_results:
            res_counter[res.result] += 1

        if res_counter[TestResult.TestEval.ABORTED] > 0:
            self.result = TestResult.TestEval.ABORTED
        elif res_counter[TestResult.TestEval.FAIL] > 0:
            self.result = TestResult.TestEval.FAIL
        elif res_counter[TestResult.TestEval.ERROR] > 0:
            self.result = TestResult.TestEval.ERROR
        elif self.program_modified:
            self.result = TestResult.TestEval.INCOMPLETE
        elif res_counter[TestResult.TestEval.PASS] > 0:
            self.result = TestResult.TestEval.PASS
        else:
            self.result = TestResult.TestEval.UNKNOWN
        # A run made while a required calibration was not valid (admin override) can never pass
        if (self.calibrations or {}).get('invalid') and self.result in (
                TestResult.TestEval.PASS, TestResult.TestEval.INCOMPLETE):
            self.result = TestResult.TestEval.INVALID

    @staticmethod
    def from_dict(d, tests):
        tester = {
            "name": d['tester'],
            "version": d['tester_ver']
        }
        dut = {
            "name": d['dut'],
            "description": d['dut_desc'],
            "product_id": d['dut_product_id'],
            "image": d['dut_image']
        }
        program = {
            "name": d['program'],
            "description": d['program_desc'],
            "attr": d.get('program_attr', {}),
            "kind": d.get('run_kind') or 'production',
        }

        run = TestRun(tester=tester, dut=dut, program=program)
        run.start_date = TestRun.parse_db_date(d['start_date'])
        run.end_date = TestRun.parse_db_date(d['end_date'])     # None: still running
        run.result = TestResult.TestEval[d['result']]

        for t in tests:
            res = TestResultFactory().from_dict(t)
            run.append_result(res)

        run.log = d['log']
        if d['attachment']:
            run.attachment.write(d['attachment'])
        run.attachments_exist = len(run.attachment.getbuffer()) > 0
        run.program_modified = d.get('program_modified', False)
        run.operator = d.get('operator', '')
        run.serial_number = d.get('serial_number', '')
        run.config_hash = d.get('config_hash', '')
        run.station_config_hash = d.get('station_config_hash', '') or ''
        for key in ('station_id', 'hostname', 'framework_version', 'python_version', 'os',
                    'abort_reason', 'aborted_by', 'lock_status'):
            setattr(run, key, d.get(key) or '')
        run.metadata = d.get('metadata') or {}
        run.lock_details = d.get('lock_details') or {}
        run.calibrations = d.get('calibrations') or {}
        run.software = d.get('software') or {}
        run.reference = d.get('reference') or {}
        for key in ('run_uuid', 'started_at', 'ended_at'):
            setattr(run, key, d.get(key) or '')

        return run
