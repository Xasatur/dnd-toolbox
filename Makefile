install:
	python -m pip install -r requirements.txt
	python -m pip install --no-deps -e .

test:
	python -m pytest tests

format:
	python -m black src

lint:
	python -m flake8 src

run:
	python run.py
