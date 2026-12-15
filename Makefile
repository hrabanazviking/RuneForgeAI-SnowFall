build:
	./build.sh
test:
	python3 -m unittest discover -s tests -v
.PHONY: build test
