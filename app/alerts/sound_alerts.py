import pygame
import logging
import os
from pathlib import Path
from app.core.config import settings

logger = logging.getLogger(__name__)

class SoundAlertManager:
    def __init__(self):
        self.initialized = False
        self._initialize_pygame()

    def _initialize_pygame(self):
        try:
            pygame.mixer.init()
            self.initialized = True
            logger.info("Sound alert system initialized")
        except Exception as e:
            logger.error(f"Failed to initialize sound system: {e}")
            self.initialized = False

    def play_alert_sound(self, alert_type: str = "default"):
        if not settings.alert_sound_enabled:
            return
        if not self.initialized:
            # No mixer available; try system beep as fallback
            self._play_system_beep()
            return

        try:
            sound_file = self._get_sound_file(alert_type)
            if sound_file and os.path.exists(sound_file):
                sound = pygame.mixer.Sound(sound_file)
                sound.play()
                logger.info(f"Played alert sound: {alert_type}")
            else:
                self._play_system_beep()
                logger.info("Played system beep (sound file not found)")
        except Exception as e:
            logger.error(f"Failed to play alert sound: {e}")
            self._play_system_beep()

    def _get_sound_file(self, alert_type: str) -> str:
        base_path = Path(settings.alert_sound_file).parent
        sound_files = {
            "price_alert": base_path / "price_alert.wav",
            "portfolio_alert": base_path / "portfolio_alert.wav",
            "error": base_path / "error.wav",
            "default": Path(settings.alert_sound_file)
        }
        return str(sound_files.get(alert_type, sound_files["default"]))

    def _play_system_beep(self):
        try:
            import sys
            if sys.platform == "darwin":  # macOS
                os.system("afplay /System/Library/Sounds/Glass.aiff")
            elif sys.platform.startswith("linux"):
                os.system("aplay /usr/share/sounds/alsa/Front_Left.wav 2>/dev/null || echo -e '\\a'")
            elif sys.platform == "win32":
                import winsound
                winsound.Beep(1000, 500)
            else:
                print('\a')  # Terminal bell
        except Exception as e:
            logger.error(f"Failed to play system beep: {e}")
            print('\a')

    def create_default_sound_files(self):
        """Ensure default sound files exist. Uses numpy if available, otherwise pure Python.

        Files created in the same folder as settings.alert_sound_file:
        - alert.wav, price_alert.wav, portfolio_alert.wav, error.wav
        """
        try:
            base_path = Path(settings.alert_sound_file).parent
            base_path.mkdir(parents=True, exist_ok=True)

            try:
                import numpy as np  # type: ignore
                import wave

                def create_tone_np(filename: str, frequency: int, duration: float):
                    sample_rate = 44100
                    frames = int(duration * sample_rate)
                    waveform = np.sin(2 * np.pi * frequency * np.linspace(0, duration, frames))
                    waveform = (waveform * 32767).astype(np.int16)
                    with wave.open(str(base_path / filename), 'w') as wave_file:
                        wave_file.setnchannels(1)
                        wave_file.setsampwidth(2)
                        wave_file.setframerate(sample_rate)
                        wave_file.writeframes(waveform.tobytes())

                creator = create_tone_np
            except Exception:
                # Fallback without numpy
                import wave, struct, math

                def create_tone_py(filename: str, frequency: int, duration: float):
                    sample_rate = 44100
                    frames = int(duration * sample_rate)
                    with wave.open(str(base_path / filename), 'w') as wave_file:
                        wave_file.setnchannels(1)
                        wave_file.setsampwidth(2)
                        wave_file.setframerate(sample_rate)
                        for i in range(frames):
                            # simple sine wave
                            value = int(32767.0 * math.sin(2.0 * math.pi * frequency * (i / sample_rate)))
                            wave_file.writeframes(struct.pack('<h', value))

                creator = create_tone_py

            # Create files if they don't exist
            def ensure(filename: str, freq: int, dur: float):
                fpath = base_path / filename
                if not fpath.exists():
                    creator(filename, freq, dur)

            ensure("alert.wav", 800, 0.5)
            ensure("price_alert.wav", 1000, 0.3)
            ensure("portfolio_alert.wav", 600, 0.7)
            ensure("error.wav", 400, 1.0)

            logger.info(f"Default sound files are present in {base_path}")

        except Exception as e:
            logger.error(f"Failed to create default sound files: {e}")

sound_alert_manager = SoundAlertManager()
