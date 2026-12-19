"""Create a fake support-call recording (samples/support_call.wav) using the
text-to-speech voices built into Windows, two voices = agent and customer.
The conversation is fictional.

    python -m call_summarizer.make_sample_call
"""
from __future__ import annotations

import subprocess
import tempfile
import wave
from pathlib import Path

HERE = Path(__file__).parent

CALL = [
    ("agent", "Thank you for calling DemoPay support, this is Neha. How can I help you today?"),
    ("customer", "Hi Neha. I paid my electricity bill of two thousand four hundred rupees yesterday, the money was deducted from my bank, but the app still shows the payment as failed."),
    ("agent", "I'm sorry about that. Can you share the transaction ID from your bank SMS?"),
    ("customer", "Yes, it is T X N nine eight seven six five four."),
    ("agent", "Thank you. I can see the transaction is stuck in pending with the biller. This usually happens when the gateway times out on a slow network."),
    ("customer", "So will I get my money back? I don't want to pay twice, the due date is this Friday."),
    ("agent", "Please don't pay again. I am raising a priority ticket with our payments team. Either the bill will be marked paid, or the refund will reach your account within forty eight hours."),
    ("customer", "Okay. Can you also send me something in writing?"),
    ("agent", "Sure. I will email you the ticket number and a confirmation today, and I will call you back on Thursday to make sure it is resolved before your due date."),
    ("customer", "That works. Thanks for the help."),
    ("agent", "You're welcome. Have a nice day."),
]

PS = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$voices = $s.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo }
$female = $voices | Where-Object { $_.Gender -eq 'Female' } | Select-Object -First 1
$male = $voices | Where-Object { $_.Gender -eq 'Male' } | Select-Object -First 1
if ('{who}' -eq 'agent' -and $female) { $s.SelectVoice($female.Name) }
elseif ($male) { $s.SelectVoice($male.Name) }
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$s.SetOutputToWaveFile('{out}', $fmt)
$s.Speak(@'
{text}
'@)
$s.Dispose()
"""


def main() -> None:
    out_dir = HERE / "samples"
    out_dir.mkdir(exist_ok=True)
    target = out_dir / "support_call.wav"
    with tempfile.TemporaryDirectory() as tmp, wave.open(str(target), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        silence = b"\x00\x00" * (16000 // 2)  # 0.5 s gap between turns
        for i, (who, text) in enumerate(CALL):
            part = Path(tmp) / f"{i}.wav"
            script = PS.replace("{who}", who).replace("{out}", str(part)).replace("{text}", text)
            subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)
            with wave.open(str(part)) as r:
                w.writeframes(r.readframes(r.getnframes()))
            w.writeframes(silence)
    print("wrote", target)


if __name__ == "__main__":
    main()
