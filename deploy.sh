#!/bin/bash

# Exit immediately if a command exits with a non-zero status
set -e

echo "🚀 Starting Deployment Setup for Transcriber..."

# 1. Check for Python
if ! command -v python3 &> /dev/null && ! command -v python &> /dev/null; then
    echo "❌ Error: Python could not be found. Please install Python and try again."
    exit 1
fi

# 2. Create a virtual environment if it doesn't exist
if [ ! -d "venv" ] && [ ! -d "env" ]; then
    echo "📦 Creating a new Python virtual environment in 'venv'..."
    python3 -m venv venv || python -m venv venv
else
    echo "✅ Virtual environment already exists."
fi

# 3. Activate the virtual environment
echo "🔄 Activating virtual environment..."
source ./venv/bin/activate || source ./venv/Scripts/activate || source ./env/bin/activate || source ./env/Scripts/activate

# 4. Upgrade pip
echo "⬆️  Upgrading pip..."
python3 -m pip install --upgrade pip || python -m pip install --upgrade pip || pip install --upgrade pip

# 5. Install dependencies
pip install torch==2.5.1+cu121 torchaudio==2.5.1+cu121 torchvision==0.20.1+cu121 --index-url https://download.pytorch.org/whl/cu121
if [ -f "requirements.txt" ]; then
    echo "📥 Installing dependencies from requirements.txt..."
    pip install -r requirements.txt --extra-index-url https://download.pytorch.org/whl/cu121
else
    echo "⚠️  Warning: requirements.txt not found!"
fi

# 6. Create TTS Environment (env_tts)
if [ ! -d "env_tts" ]; then
    echo "📦 Creating a new Python virtual environment in 'env_tts'..."
    python3 -m venv env_tts || python -m venv env_tts
else
    echo "✅ Virtual environment 'env_tts' already exists."
fi

echo "🔄 Activating TTS virtual environment..."
source ./env_tts/bin/activate || source ./env_tts/Scripts/activate

echo "⬆️  Upgrading pip in env_tts..."
python3 -m pip install --upgrade pip || python -m pip install --upgrade pip || pip install --upgrade pip

if [ -f "requirements_tts.txt" ]; then
    echo "📥 Installing dependencies from requirements_tts.txt..."
    pip install -r requirements_tts.txt
else
    echo "⚠️  Warning: requirements_tts.txt not found!"
fi

# 7. Start the whole AI system using run.sh
echo "🌟 Setup complete! Starting the entire Voice AI Sales Agent..."
bash ./run.sh
