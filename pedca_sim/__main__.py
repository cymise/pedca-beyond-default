from .cli import main

# 가드가 필요하다: runner.py의 병렬 실행이 spawn 방식이라 자식 프로세스가
# 메인 모듈을 다시 import 한다. 가드가 없으면 main()이 재귀 실행된다.
if __name__ == "__main__":
    raise SystemExit(main())
