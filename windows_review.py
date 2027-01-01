"""只读取标准 Windows ARM64 构建库的指定作业，各组按派发顺序锁定。"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path("cm/xtask/src/ci").resolve()))
from environment import execution_inputs
from monitor import api
from nextest import digest, parse, passed
from performance import document, emit, paired, rust_intervals, service_times
from proof import decode
from retention import summary
from review import require
from timeline import intervals, job_times, timestamp

MAIN = "271b476b9fd194f3cf88adf6024bb7ce9abd0c80"
BASE = "8afcafaeaaef8a58600708925204dacaebf702de"
CANDIDATE = "03dcb9e02ea38dae71189f0db364242198cac79c"
WORKER = "21d76a9b0cab32b270625c3b8955e91683462017"
REPO = "DS-Dev-Org/CM-build-windows-arm64"
URL = f"repos/{REPO}/actions"
PAIRS = [
    [[{"id":53130018417,"created_at":"2027-01-01T11:09:40Z","jobs":[[164524189963,"2027-01-01T11:09:44Z","2027-01-01T11:10:13Z"],[164524371725,"2027-01-01T11:10:30Z","2027-01-01T11:11:02Z"]],"dispatch":[18397367901,"sha256:a5554e181f81fb5d2c2bfd9a05d0662714f4fb34f3bda0f7c8ab72aad7be2681"]},53130170490],[{"id":53130018312,"created_at":"2027-01-01T11:09:40Z","jobs":[[164524189347,"2027-01-01T11:09:43Z","2027-01-01T11:10:13Z"],[164524370773,"2027-01-01T11:10:27Z","2027-01-01T11:11:01Z"]],"dispatch":[18397863230,"sha256:78f986350ed46d545ffc4820dee183e35e3830c82bd1765b10230b9bb7ba7660"]},53130163048]],
    [[{"id":53130029310,"created_at":"2027-01-01T11:09:46Z","jobs":[[164524222839,"2027-01-01T11:09:49Z","2027-01-01T11:10:23Z"],[164524432106,"2027-01-01T11:10:25Z","2027-01-01T11:11:03Z"]],"dispatch":[18397547767,"sha256:b205f1c3453cda17ec9ddd762d2b42e59c11903f9923ea8547a4f9a0b42d15bd"]},53130170154],[{"id":53130123130,"created_at":"2027-01-01T11:10:34Z","jobs":[[164524513682,"2027-01-01T11:10:38Z","2027-01-01T11:11:11Z"],[164524709374,"2027-01-01T11:11:29Z","2027-01-01T11:12:07Z"]],"dispatch":[18398016218,"sha256:117adcd6c7893bb2f25d282754ab655fbdc8461999347cb93405ebda677e644d"]},53130285192]],
    [[{"id":53130148299,"created_at":"2027-01-01T11:10:48Z","jobs":[[164524582718,"2027-01-01T11:10:50Z","2027-01-01T11:11:20Z"],[164524758918,"2027-01-01T11:11:22Z","2027-01-01T11:12:01Z"]],"dispatch":[18397113507,"sha256:32d97dded38cf05a67f19598a71c584292ded1780ea755a92d03effb8972b06e"]},53130273561],[{"id":53130133218,"created_at":"2027-01-01T11:10:39Z","jobs":[[164524536951,"2027-01-01T11:10:42Z","2027-01-01T11:11:10Z"],[164524704484,"2027-01-01T11:11:12Z","2027-01-01T11:11:47Z"]],"dispatch":[18398156482,"sha256:f8196ed43fb59f367be185261475dbd60ba87be1608d8b99cd1728757d2b7d2c"]},53130250040]],
    [[{"id":53130157624,"created_at":"2027-01-01T11:10:53Z","jobs":[[164524614928,"2027-01-01T11:10:56Z","2027-01-01T11:11:30Z"],[164524816994,"2027-01-01T11:11:31Z","2027-01-01T11:12:01Z"]],"dispatch":[18398315344,"sha256:58ee6626e447b5da6001653184ca065794eee736645951d35b4439dd129aab77"]},53130278130],[{"id":53130156875,"created_at":"2027-01-01T11:10:53Z","jobs":[[164524612070,"2027-01-01T11:11:15Z","2027-01-01T11:11:46Z"],[164524909835,"2027-01-01T11:11:48Z","2027-01-01T11:12:27Z"]],"dispatch":[18397582143,"sha256:9da14afc40304f2c9d6189524d176ba17222a8c5def19dd75ab74b50fb7a13bd"]},53130321169]],
    [[{"id":53130166838,"created_at":"2027-01-01T11:10:58Z","jobs":[[164524642189,"2027-01-01T11:11:01Z","2027-01-01T11:11:31Z"],[164524823638,"2027-01-01T11:11:33Z","2027-01-01T11:12:13Z"]],"dispatch":[18396374965,"sha256:18a89ad82f5383685bbf77d01b191a92dd9a9f3f22ea683ac6b306b16b329123"]},53130298148],[{"id":53130166944,"created_at":"2027-01-01T11:10:58Z","jobs":[[164524642627,"2027-01-01T11:11:13Z","2027-01-01T11:11:43Z"],[164524897234,"2027-01-01T11:11:48Z","2027-01-01T11:12:17Z"]],"dispatch":[18398012275,"sha256:c5e807cf84c1101c1c7a6955fce015a65041fefef035c50bdd90a51ecdd7fd0e"]},53130306785]],
]


def receipt(items, run, label, name):
    key = f"cm-{label}-{run['id']}-1"
    item, = [i for i in items if i["name"] == key]
    source = item["workflow_run"]
    require(not item["expired"] and source["id"] == run["id"] and source["head_sha"] == WORKER
            and source["head_branch"] == "ci-test" and 0 < item["size_in_bytes"] <= 8 << 20, key)
    raw = api(f"{URL}/artifacts/{item['id']}/zip", binary=True)
    return [item["id"], item["digest"]], decode(raw, item, name)


def stored_value(value):
    return json.loads(subprocess.check_output(["cm/target/debug/report_roundtrip"],
                      input=json.dumps(value, ensure_ascii=False, allow_nan=False).encode()))


def check_run(run_id, controller, sha):
    path = f"{URL}/runs/{run_id}"
    run = api(path)
    require(run["id"] == run_id and run["repository"]["full_name"] == REPO and run["run_attempt"] == 1
            and run["event"] == "workflow_dispatch" and run["head_sha"] == WORKER
            and run["head_branch"] == "ci-test" and run["path"] == ".github/workflows/build.yml"
            and run["conclusion"] == "success", "运行归属")
    jobs = api(path + "/attempts/1/jobs")["jobs"]
    job, = [j for j in jobs if j["conclusion"] != "skipped"]
    require(job["name"] == "verify" and job["conclusion"] == "success" and job["labels"] == ["windows-11-arm"]
            and job["head_sha"] == WORKER and all(j["name"] in ("verify", "native-smoke") for j in jobs), "作业")
    items = api(path + "/artifacts")["artifacts"]
    route, route_data = receipt(items, run, "route", "route.json")
    artifact, raw = receipt(items, run, "test-report", "cache-report.json")
    metrics, compact = receipt(items, run, "performance-worker", "summary.json")
    plan = route_data["plan"]
    require(plan["source"]["sha"] == raw["sha"] == sha and plan["source"] == raw["source"]
            and plan["dispatch"] == raw["dispatch"] == dict(sha=MAIN, run_id=controller["id"], attempt=1)
            and plan["worker"] == raw["worker"] and raw["worker"]["sha"] == WORKER
            and plan["reuse"] == raw["reuse"] == "rebuild" and plan["pipeline"] == "standard"
            and plan["stages"] == ["setup","compile","test","report"] and not plan["suites"]
            and raw["run_id"] == run_id and raw["attempt"] == 1 and plan["cache"]["write"] is False
            and raw["cache_write"] is False and all(v["status"] == "not_allowed" for v in raw["save"].values()),
            "派发和缓存边界")
    # 汇总由 Python 直接写出，worker 的完整报告由 Rust 解析后再写出。
    measured = document(raw, "worker")
    require(compact == summary(measured), "Python 汇总原件")
    stored = stored_value(measured)
    require(raw["performance"] == stored, "Rust 持久化原件")
    rate = measured["caches"]["sccache"]
    require(rate["requests"] > 0 and rate["rate"] == rate["hits"] / rate["requests"], "原始命中率")
    print("cache evidence", run_id, rate["hits"], rate["requests"], rate["rate"], stored["caches"]["sccache"]["rate"])
    test, = raw["rust_tests"]
    ev = test["evidence"]
    programs = raw["programs"]
    inputs = test["inputs"]
    require(raw["tests"] == "passed" and raw["required_stages_passed"] and test["starts"] == 1
            and test["retries"] == 0 and passed(test) and test["counts"]["passed"] == 248
            and test["counts"]["ignored"] == 10 and test["counts"]["unrun"] == 0
            and ev["junit"] == test["sha256"] and ev["workflow"] == WORKER and ev["repository"] == REPO
            and ev["run"] == str(run_id) and ev["attempt"] == "1" and ev["passed"] and ev["uuid"] == test["uuid"]
            and digest(test["selection"]) == inputs["selection"] and digest(inputs) == test["fingerprint"] == ev["execution"]
            and digest(ev) == test["evidence_sha256"], "测试执行及清单")
    require(len(programs) == 26 and raw["compile_counts"] == dict.fromkeys(programs, 1)
            and all(p["action"] == "compiled" and not p["unknown"] for p in programs.values())
            and sorted(p["sha256"] for k,p in programs.items() if k != "host")
            == sorted([*inputs["binaries"].values(), *inputs["mods"].values()]), "程序与实际执行")
    info = raw["environments"]["worker"]
    require(info["identity"]["execution"] == "native" and info["identity"]["arch"] == "aarch64", "架构")
    require(info["tools"]["msvc_target"]["value"] == "arm64" and info["identity"]["runner"] == "windows-11-arm", "MSVC 目标")
    selection = {(k,n):status for k,n,status in test["selection"]}
    parsed = stored_value(parse(test["junit"].encode(), selection, True))
    require(all(test[k] == v for k,v in parsed.items()) and len(selection) == len(test["selection"]), "JUnit 原件")
    step_data = job_times(run, [job])
    row = document(raw, "worker", job["steps"])
    hosts = row["observations"]["host"]
    (a,b), = hosts["intervals_us"]
    named = {s["name"]: (timestamp(s["started_at"]), timestamp(s["completed_at"]))
             for s in job["steps"] if s["conclusion"] == "success"}
    service = service_times(job["steps"])
    early, finish = named["准备并编译"]
    require(early <= a/1e6 < b/1e6 <= finish, "独立 Host 编译区间")
    # 先扣除独立 Host，合并缓存、引导、Rust 步骤和进程内实测区间。
    service.setdefault("prepare", []).extend([ (early,a/1e6), (b/1e6,finish)])
    service["rust"] = [named["工作区测试"]]
    full = rust_intervals(raw["measurements"], raw["compiler_runs"], service)
    require(full["host"] == hosts and not any(left < b and right > a for left,right in full["rust"]["intervals_us"]),
            "重复计入 Host")
    return run, job, step_data, raw, test, row, full, dict(route=route, raw=artifact, summary=metrics)


def sample(item, sha):
    controller, run_id = item
    run, job, timing, raw, test, row, full, receipts = check_run(run_id, controller, sha)
    url = f"{URL}/jobs/{job['id']}/logs"
    try:
        data = api(url, binary=True)
    except subprocess.CalledProcessError as exc:
        if b"--allow-escape-sequences" not in exc.stderr:
            raise
        data = subprocess.check_output(["gh", "api", url, "--allow-escape-sequences"])
    env = test["inputs"]["environment"]
    image = [env["ImageOS"],env["ImageVersion"]]
    require(all(image) and all(env[k] == raw["environments"]["worker"]["audit"][k]
                               for k in ("ImageOS","ImageVersion")), "构建镜像")
    clocks = {}
    require(raw["restore"]["deps"]["status"] == "exact" and raw["restore"]["sccache"]["status"] == "prefix", "热缓存")
    for name in ("sccache", "deps"):
        key = raw["restore"][name]["key"]
        require(data.count(f"Cache restored from key: {key}".encode()) == 1, "还原键")
    issues = row["gaps"] + timing["jobs"][0]["gaps"] + [g for s in timing["steps"] for g in s["gaps"]]
    for key in ("setup","compile","test","report"):
        m = raw["measurements"][key]
        if not (m["logical_cpu"] == m["cargo_build_jobs"] == m["bootstrap_jobs"] == 4):
            issues.append(key+"-jobs")
        if m["resources"]["samples"] < 2 or m["resources"]["cpu_seconds"] is None:
            issues.append(key+"-cpu")
        usage = m["resources"]
        clock = clocks[key] = usage["job_clock"]
        ticks = clock["end_ticks"] - clock["start_ticks"]
        if (clock["seconds"] <= 0 or ticks < 0 or clock["children"] < 0 or not usage["peak"]["tree_rss_bytes"]
                or usage["cpu_seconds"] != stored_value(ticks / 10_000_000)
                or (key in ("compile","test") and not (ticks > 0 and clock["children"] > 0))):
            issues.append(key+"-clock")
    if test["peaks"].get("windows-home") != 1:
        issues.append("windows-home-overlap")
    slots = test["trace"]["jobs"]
    if slots["unknown"] or slots["observed"] != [4] or slots["slots"] != [4] or not 0 < slots["peak"] <= 4:
        issues.append("author-slots")
    inputs = execution_inputs(test["inputs"], "rust")
    require(digest(inputs) == test["effective"], "执行指纹")
    files = inputs.pop("binaries")
    require(len(files) == 24 and len(inputs["mods"]) == 1, "测试程序和辅助程序范围")
    files = files | inputs["mods"] | {"host": raw["programs"]["host"]["sha256"]}
    require(len(files) == 26 and all("upload_error" not in p for p in raw["programs"].values()), "程序暂存")
    transfers = raw["transfers"]
    require(transfers["recovered_bytes"] == 0 and transfers["stage_and_verify_us"] > 0 and
            transfers["staged_bytes"] == sum(p["size"] for p in raw["programs"].values()), "程序字节数")
    measures = {k: raw["measurements"][k]["duration_us"] for k in ("setup","compile","test")}
    times = {s["number"]: timestamp(s["completed_at"])-timestamp(s["started_at"])
             for s in job["steps"] if s["number"] in (6,7,8,19,20) and s["conclusion"] == "success"}
    require(len(times) == 5, "服务端步骤")
    selected = {
        "loader::security::verified_bytes_survive_replacement_and_source_is_unlocked",
        "state::tests::state_live_process_lease_is_released_by_sigkill",
        "store::profile::tests::nonempty_unmarked_home_and_concurrent_writer_are_rejected",
        "trust::windows::tests::bundle_snapshot_keeps_jsonl_suffix_and_cleans_up",
        "ci::author_jobs::tests::two_projects_share_four_slots_and_unrelated_work_does_not_queue",
        "ci::build::tests::independent_smoke_cases_and_failures",
        "three_versions_during_replies_do_not_lock_installation",
    }
    cases = {name:ms for _, name, _, ms in test["cases_ms"] if name in selected}
    require(selected == cases.keys(), "互斥与清理相关用例")
    require(all(state == "selected" for _,name,state in test["selection"] if name in selected), "相关用例实际执行")
    worker = timing["jobs"][0]
    trigger = timestamp(controller["created_at"])
    end = worker["end"]
    waits = [(worker["ready"], worker["start"])]
    ready = trigger
    cost = worker["runner"]
    for ident, start, finish in controller["jobs"]:
        start, finish = timestamp(start), timestamp(finish)
        require(ready <= start <= finish <= end, "主仓时间线")
        cost += finish - start
        waits.append((ready, start))
        ready = finish
    require(trigger <= worker["ready"] <= ready, "派发时间")
    details = dict(controller=controller, worker=worker, artifact=receipts, phase=row["service"],
                   host=full["host"], rust=full["rust"], resources=row["resources"],
                   fixture=test["trace"]["fixture"], slots=slots, junit=test["sha256"], uuid=test["uuid"],
                   requests=row["compilation"]["workspace"], compiles=raw["compile_counts"],
                   selection=test["counts"], execution=test["effective"], host_sha=files["host"],
                   kernel=raw["environments"]["worker"]["audit"]["release"],
                   clocks=clocks, cases_ms=cases, peaks=test["peaks"], files=files, transfers=transfers, measures_us=measures, steps_s=times,
                   restore=raw["restore"], caches=row["caches"])
    return dict(entry="worker", platform="windows-arm64", pipeline="standard", scenario="warm", mode="rebuild",
                experiment="xtask.dev.sha2.opt-level=3", source=BASE, revision=sha, baseline=MAIN,
                assertions=digest(inputs), selection=inputs["selection"], case_inventory=digest(test["selection"]),
                resources=["windows-11-arm",4,*image], toolchain=digest(raw["environments"]["worker"]["tools"]),
                artifacts=digest(files), cache=digest(raw["restore"]), result=digest(test["counts"]),
                executed=row["executed"], status=run["conclusion"], issues=issues, origin=f"{REPO}/{run_id}/1/{job['id']}",
                rust=full["rust"]["seconds"], rust_us=full["rust"]["duration_us"], runner=cost, wall=end-trigger,
                queue=intervals(waits)["seconds"], evidence=details)


pairs = [[sample(a, BASE), sample(b, CANDIDATE)] for a,b in PAIRS]
for side in zip(*pairs):
    if len({s["artifacts"] for s in side}) != 1:
        for s in side:
            s["issues"].append("unstable-programs")
for left, right in pairs:
    if left["evidence"]["files"] != right["evidence"]["files"]:
        left["issues"].append("different-programs")
result = paired(pairs)
print(result["summary"])
with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
    emit([result], f)
    print("\n| 基线作业 | 候选作业 | Rust 秒 | 夹具归档秒 | 加载秒 | 降幅或排除原因 |\n|---|---|---|---|---|---|", file=f)
    for pair in result["pairs"]:
        left, right = pair["baseline"], pair["candidate"]
        sides = left, right
        jobs = [s["evidence"]["worker"]["id"] for s in sides]
        times = " → ".join(f"{s['rust']:.3f}" for s in sides)
        archive, load = [" → ".join(f"{s['evidence']['fixture'][key]['seconds']:.3f}" for s in sides)
                         for key in ("archive","load")]
        status = ", ".join(pair["excluded"]) or f"{pair['reduction']:.3f}%"
        print(f"| {jobs[0]} | {jobs[1]} | {times} | {archive} | {load} | {status} |", file=f)
Path("worker-pairs.json").write_text(json.dumps(result, ensure_ascii=False, allow_nan=False), encoding="utf-8")
