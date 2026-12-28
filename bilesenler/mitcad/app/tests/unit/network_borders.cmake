# SPDX-License-Identifier: MIT
# Boundary Surface's Network continuing the faces beside its outer curves, on
# a command state (app/COMMANDS.md "Networks and lofts that continue the
# faces beside them").
target_sources(test_app PRIVATE tests/network_borders.cpp commands/NetworkBorders.cpp commands/NetworkBorders.hpp
               framework/Command.cpp framework/Command.hpp)
