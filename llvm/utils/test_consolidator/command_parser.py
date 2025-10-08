import re
from dataclasses import dataclass
from typing import Optional

# Regex to match command line arguments
CL_ARG_REGEX = re.compile(
    r"""[a-zA-Z0-9-_\%\'\"\/\\\.\*\=\,\+\:\(\)\<\>\?\;\&\(\)][a-zA-Z0-9-_\%\'\"\/\\\.\*\=\,\+\:\(\)\<\>\?\;\&\(\)]*"""
)

@dataclass
class CommandArgs:
    args: list[str]

    def has_arg(self, arg_name: str) -> bool:
        """
        True if arg_name -arg_name or --arg_name or -(-)arg_name=... is passed
        """
        passed = [arg.split("=", maxsplit=1)[0] for arg in self.args]
        return any([
            arg_name in passed,
            f"-{arg_name}" in passed,
            f"--{arg_name}" in passed,
        ])


    def get_arg_value(self, arg_name: str) -> str:
        """
        If -(-)arg_name=value or -(-)arg_name value are passed, returns value
        Otherwise asserts false
        """

        values = self.get_arg_values(arg_name)
        assert len(values) == 1

        return values[0]


    def get_arg_value_or(self, arg_name: str, default_value: str) -> str:
        """
        If -(-)arg_name=value or -(-)arg_name value are passed, returns value
        Otherwise returns default_value
        """

        values = self.get_arg_values(arg_name)
        assert len(values) <= 1

        if values:
            return values[0]
        else:
            return default_value

    def get_arg_values(self, arg_name: str) -> list[str]:
        values: list[str] = []
        next_is_value = False

        for arg in self.args:
            if next_is_value:
                values.append(arg)
                next_is_value = False
                continue

            arg = arg.split("=", maxsplit=1)

            if arg[0] == f"-{arg_name}" or arg[0] == f"--{arg_name}":
                if len(arg) == 1:
                    next_is_value = True
                else:
                    values.append(arg[1])

        return values



@dataclass
class Command:
    executable: str
    args: CommandArgs
    file_in: Optional[str]
    file_out: Optional[str]


@dataclass
class CommandPipeline:
    commands: list[Command]
        

# In the following functions, `words` is (command_line.split().reverse())
# Reversed as popping from back is faster


def eat_str(words: list[str], match: str) -> bool:
    if not words:
        return False
    elif words[-1] != match:
        return False

    words.pop()
    return True


def eat_arg(words: list[str]) -> Optional[str]:
    if not words:
        return None
    elif not CL_ARG_REGEX.fullmatch(words[-1]):
        return None

    return words.pop()



def parse_command(words: list[str]) -> Optional[Command]:
    if not words:
        return None

    executable = words.pop(-1)
    command = Command(executable, CommandArgs([]), None, None)

    while True:
        if eat_str(words, "<"):
            file_in = eat_arg(words)
            if file_in is None:
                return None
            command.file_in = file_in
        elif eat_str(words, ">"):
            file_out = eat_arg(words)
            if file_out is None:
                return None
            command.file_out = file_out
        else:
            arg = eat_arg(words)
            if arg is not None:
                command.args.args.append(arg)
            else:
                break


    return command


def parse_command_pipeline(words: list[str]) -> Optional[CommandPipeline]:
    first = parse_command(words)
    if first is None:
        return None
    commands = [first]

    while eat_str(words, "|"):
        command = parse_command(words)
        if command is None:
            return None

        commands.append(command)

    return CommandPipeline(commands)


def parse_command_line(line: str) -> Optional[CommandPipeline]:
    words = line.replace("|", " | ").split()
    words.reverse()
    return parse_command_pipeline(words)
