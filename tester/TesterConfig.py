from dataclasses import dataclass, field
from typing import Literal, Optional, Type
import pathlib


CORPORATE_CLASSIFICATIONS = ('Public', 'Internal', 'Confidential', 'Restricted')
SECURITY_CLASSIFICATIONS = ('Unclassified', 'Restricted', 'Secret', 'Top-Secret')

CorporateClassification = Literal['Public', 'Internal', 'Confidential', 'Restricted']
SecurityClassification = Literal['Unclassified', 'Restricted', 'Secret', 'Top-Secret']


@dataclass
class TesterConfig:
    db_config: str  # Database configuration string (file path for SQLite, connection string for PostgreSQL)
    station_config_file: str
    duts_file: str
    log_dir: Optional[str] = field(default='./logs')
    ui: bool = field(default=True)
    name: str = field(default='Tester')
    description: str = field(default='Tester description')
    version: str = field(default='0.0.0')
    station_config_class: Optional[Type] = field(default=None)
    debug_reload: bool = field(default=False)
    require_login: bool = field(default=True)
    ssl_cert_file: Optional[str] = field(default=None)
    ssl_key_file: Optional[str] = field(default=None)
    company_name: Optional[str] = field(default=None)  # Shown in the UI sidebar and reports
    company_logo: Optional[str] = field(default=None)  # Image file path (png/jpg/svg) shown in the UI sidebar and reports
    app_icon: Optional[str] = field(default=None)      # Browser favicon & desktop app icon (ico/png/svg); defaults to tester icon
    tester_part_number: Optional[str] = field(default=None)     # Tester / station hardware P/N (overridable per station)
    tester_revision: Optional[str] = field(default=None)        # Tester / station hardware revision
    tester_sw_name: Optional[str] = field(default=None)         # Tester software / application name (defaults to name)
    tester_sw_part_number: Optional[str] = field(default=None)  # Tester software / application P/N
    tester_sw_revision: Optional[str] = field(default=None)     # Tester software / application revision (defaults to version)
    config_name: Optional[str] = field(default=None)            # Tester configuration name (overridable in duts.json)
    config_part_number: Optional[str] = field(default=None)     # Tester configuration P/N (overridable in duts.json)
    config_revision: Optional[str] = field(default=None)        # Tester configuration revision (overridable in duts.json)
    report_form_version: Optional[str] = field(default=None)    # Report form version (e.g. "1.0")
    corporate_classification: Optional[CorporateClassification] = field(default=None)
    security_classification: Optional[SecurityClassification] = field(default=None)
    report_footer: Optional[str] = field(default=None)          # Legal / confidentiality footer shown on reports
    demo_mode: bool = field(default=False)                      # Simulated hardware mode; marks runs & watermarks reports DEMO

    def __post_init__(self) -> None:
        if self.corporate_classification is not None and self.corporate_classification not in CORPORATE_CLASSIFICATIONS:
            raise ValueError(
                f"corporate_classification must be one of {CORPORATE_CLASSIFICATIONS}, "
                f"got {self.corporate_classification!r}"
            )
        if self.security_classification is not None and self.security_classification not in SECURITY_CLASSIFICATIONS:
            raise ValueError(
                f"security_classification must be one of {SECURITY_CLASSIFICATIONS}, "
                f"got {self.security_classification!r}"
            )

    # Backward compatibility property
    @property
    def db_file(self) -> str:
        """Backward compatibility property for db_file."""
        return self.db_config
