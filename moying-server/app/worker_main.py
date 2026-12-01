"""Arq Worker 运行入口。"""

from arq import run_worker

from app.tasks.worker import WorkerSettings


def main() -> None:
    run_worker(WorkerSettings)


if __name__ == "__main__":
    main()
