#!/bin/bash
set -e
open -a Docker
open -a Ollama
printf 'Once Docker is ready, run: docker start job-radar-searxng\nThen run the doctor command.\n'
