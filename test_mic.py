import sounddevice as sd
import numpy as np
import time

def test_mic():
    print("Testing default microphone...")
    print(f"Default device: {sd.default.device}")
    
    # Record for 3 seconds
    print("\nSPEAK NOW for 3 seconds...")
    try:
        audio = sd.rec(int(16000 * 3), samplerate=16000, channels=1, dtype='float32')
        sd.wait()  # Wait until recording is finished
        
        # Calculate energy (RMS)
        energy = float(np.sqrt(np.mean(audio ** 2)))
        print(f"\n✅ Recording finished!")
        print(f"Energy level: {energy:.6f}")
        
        if energy == 0.0:
            print("\n❌ COMPLETE SILENCE DETECTED (Energy = 0.0)!")
            print("Python is not receiving any audio. Check your Windows Privacy settings (allow desktop apps to access microphone) or make sure the correct default microphone is selected in Windows.")
        elif energy < 0.005:
            print("\n⚠️ Audio is very quiet (Energy < 0.005).")
            print("The server will ignore this as background noise. Speak louder, increase mic volume, or change the SILENCE_ENERGY in app/streaming/server.py.")
        else:
            print("\n✅ Microphone is working loud and clear! (Energy >= 0.005)")
            
    except Exception as e:
        print(f"Error testing microphone: {e}")

if __name__ == '__main__':
    test_mic()
