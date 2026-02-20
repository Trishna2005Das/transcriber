
import sys
import os

# Add the project root to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '.')))

from app.asr.fuzzy_normalizer import normalize_text

def test_normalization():
    input_text = "hi mera naam samuel hai main doremon ka chahta bhai hoon"
    print(f"Original: {input_text}")
    normalized = normalize_text(input_text)
    print(f"Normalized: {normalized}")
    
    expected_snippets = ["chota bhai", "doremon"]
    all_passed = True
    for snippet in expected_snippets:
        if snippet not in normalized:
            print(f"FAIL: Expected '{snippet}' in output.")
            all_passed = False
    
    if all_passed:
        print("SUCCESS: specific phrases corrected.")
    else:
        print("FAILURE: validation failed.")

if __name__ == "__main__":
    test_normalization()
