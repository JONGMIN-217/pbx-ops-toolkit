"""PyInstaller 진입점. (패키지 안 모듈을 직접 지정하면 상대 import 가 깨지므로 별도 파일)"""

from pbx_ops.cli import main

raise SystemExit(main())
