#!/bin/bash

# Exit immediately if a command exits with a non-zero status
set -e

echo "🚀 Starting Deployment Setup for Transcriber..."

# 1. Check for Python 3
if ! command -v python3 &> /dev/null
then
    echo "❌ Error: python3 could not be found. Please install Python 3 and try again."
    exit 1
fi

# 2. Create a virtual environment if it doesn't exist
if [ ! -d "venv" ]; then
    echo "📦 Creating a new Python virtual environment in 'venv/..."
    python3 -m venv venv
else
    echo "✅ Virtual environment 'venv' already exists."
fi

# 3. Activate the virtual environment
echo "🔄 Activating virtual environment..."
source venv/bin/activate

# 4. Upgrade pip
echo "⬆️  Upgrading pip..."
pip install --upgrade pip

# 5. Install dependencies
pip install torch==2.5.1+cu121 torchaudio==2.5.1+cu121 torchvision==0.20.1+cu121 --index-url https://download.pytorch.org/whl/cu121
if [ -f "requirements.txt" ]; then
    echo "📥 Installing dependencies from requirements.txt..."
    pip install -r requirements.txt --extra-index-url https://download.pytorch.org/whl/cu121
else
    echo "⚠️  Warning: requirements.txt not found!"
fi

# 6. Start the FastAPI server
echo "🌟 Starting the FastAPI server..."
# Using the standard command from run.sh
uvicorn app.main:app --host 0.0.0.0 --port 8000
