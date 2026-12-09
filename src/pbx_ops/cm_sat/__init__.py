"""CM SAT 출력 분석기.

SAT 화면 출력을 붙여 넣으면 명령 종류를 판별하고, 이상 항목을 표로 뽑는다.
"""

from .analyzer import analyze_text, AnalysisResult
from .models import Finding, Severity

__all__ = ["analyze_text", "AnalysisResult", "Finding", "Severity"]
