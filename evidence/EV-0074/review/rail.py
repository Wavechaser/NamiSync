from common import *
from compare import fixture
from namisync.interfaces.web.drain import TaskRegistry, _TaskState
from namisync.workflows.views import SetupOptionsView, PreservationSettingsView
from types import SimpleNamespace
from threading import Event
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict

snapshot = fixture()
def scenario(rail, sample):
    a,b = "task-"+"1"*32,"task-"+"2"*32
    opened, waiting = Event(), Event()
    def get(task,request):
        assert task==a and request=="1"*32
        opened.set()
        return snapshot
    settings = SetupOptionsView((),"trash",True,PreservationSettingsView(False,True,False),False,True)
    registry = TaskRegistry(SimpleNamespace(get_task_comparison=get,read_setup_options=lambda:settings))
    registry._tasks[a]=_TaskState(a,None,time.monotonic,task_kind="comparison",session_kind="comparison",
            session_id="2"*32,request_id="1"*32,terminal_record=SimpleNamespace(state="completed"),session_released=True)
    registry._tasks[b]=_TaskState(b,None,time.monotonic)
    registry._rail.extend([a,b])
    expected = registry.list_tasks()
    original = registry._task_summary
    def enter(task):
        if task.task_id==a:
            waiting.set()
        return original(task)
    registry._task_summary = enter
    gc.collect()
    with ThreadPoolExecutor(max_workers=2) as pool:
        opening = pool.submit(registry.read_comparison,a,"summary")
        assert opened.wait(5)
        if rail:
            read = pool.submit(registry.list_tasks)
            assert waiting.wait(5) and not read.done()
        assert not opening.done()
        setup = timed(sample,registry.read_task_setup,b)
        assert setup.setup_state=="default" and setup.options==settings
        summary = opening.result(timeout=10)
        assert summary["total"]==150000
        if rail:
            assert read.result(timeout=10)==expected
        check(sample, (asdict(setup),summary,asdict(expected)))
        report.setdefault("counts",{})[sample]=len(expected.tasks)

for i,rail in enumerate((True,False,False,True)):
    scenario(rail,"rail-"+str(rail)+"-"+str(i))
finish("rail")
