"""5-step guided onboarding wizard preserving objectName contracts."""
from __future__ import annotations

from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QVBoxLayout

from ..components.buttons import AppButton

_STEPS = (
    ("Welcome to Crescent", "Play foreign games seamlessly with OCR, Text Hooks, and Wayland-native overlays."),
    ("Choose your languages", "Set source and target languages in the top bar or inside your active profile."),
    ("Select capture or hook mode", "Use OCR region capture for any game, or attach a Text Hook for visual novels."),
    ("Configure your translator", "Enable free providers, DeepL, OpenAI-compatible APIs, or local Ollama models."),
    ("You're all set", "Use the compact floating reader while playing and expand anytime for full controls."),
)


class OnboardingDialog(QDialog):
    """First-run 5-step setup wizard."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self.setObjectName("onboardingWizard")
        self.setWindowTitle(self.tr("Crescent Setup"))
        self.setModal(True)
        self.resize(500, 280)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        self._step_label = QLabel("")
        self._step_label.setObjectName("onboardingStepLabel")
        self._step_label.setProperty("role", "mono")
        root.addWidget(self._step_label)

        self._title = QLabel("")
        self._title.setProperty("role", "pageTitle")
        self._title.setWordWrap(True)
        root.addWidget(self._title)

        self._body = QLabel("")
        self._body.setProperty("role", "secondary")
        self._body.setWordWrap(True)
        root.addWidget(self._body, 1)

        btns = QHBoxLayout()
        self._skip_btn = AppButton(self.tr("Skip"), variant="ghost", compact=True, colors=controller.colors)
        self._skip_btn.setObjectName("onboardingSkipButton")
        self._skip_btn.clicked.connect(self._skip)
        btns.addWidget(self._skip_btn)
        btns.addStretch(1)

        self._back_btn = AppButton(self.tr("Back"), compact=True, colors=controller.colors)
        self._back_btn.setObjectName("onboardingBackButton")
        self._back_btn.clicked.connect(self._back)
        btns.addWidget(self._back_btn)

        self._next_btn = AppButton(self.tr("Next"), variant="primary", compact=True, colors=controller.colors)
        self._next_btn.setObjectName("onboardingNextButton")
        self._next_btn.clicked.connect(self._next)
        btns.addWidget(self._next_btn)
        root.addLayout(btns)

        self._ctrl.stateChanged.connect(self.refresh)
        self.refresh()

    def _back(self) -> None:
        step = max(0, int(getattr(self._ctrl, "onboardingStep", 0)) - 1)
        fn = getattr(self._ctrl, "setOnboardingStep", None)
        if callable(fn):
            fn(step)
        self.refresh()

    def _next(self) -> None:
        cur = int(getattr(self._ctrl, "onboardingStep", 0))
        if cur >= len(_STEPS) - 1:
            fn = getattr(self._ctrl, "completeOnboarding", None)
            if callable(fn):
                fn()
            self.accept()
            return
        fn = getattr(self._ctrl, "setOnboardingStep", None)
        if callable(fn):
            fn(cur + 1)
        self.refresh()

    def _skip(self) -> None:
        fn = getattr(self._ctrl, "skipOnboarding", None)
        if callable(fn):
            fn()
        self.reject()

    def refresh(self) -> None:
        step = max(0, min(len(_STEPS) - 1, int(getattr(self._ctrl, "onboardingStep", 0))))
        title, body = _STEPS[step]
        self._step_label.setText(f"Step {step + 1} of {len(_STEPS)}")
        self._title.setText(self.tr(title))
        self._body.setText(self.tr(body))
        self._back_btn.setEnabled(step > 0)
        self._next_btn.setText(self.tr("Finish") if step == len(_STEPS) - 1 else self.tr("Next"))
