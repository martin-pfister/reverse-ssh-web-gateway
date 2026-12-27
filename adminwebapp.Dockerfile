FROM docker.io/library/python:3.13-alpine

WORKDIR /usr/src/app

RUN pip install --no-cache-dir waitress flask

RUN addgroup -S app && adduser -S -G app app

ENV PYTHONDONTWRITEBYTECODE=1

COPY ./adminwebapp .

USER app

CMD [ "waitress-serve", "--listen=0.0.0.0:8000", "app:app"]
