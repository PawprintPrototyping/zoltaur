#!/usr/bin/env bash
services="control zoltaur"
cp *service $HOME/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user --now enable $services
