"""Console helper retains redirected logs and supports frozen spawn workers."""
import multiprocessing

if __name__ == '__main__':
    multiprocessing.freeze_support()
    import sys
    if sys.stdout:
        sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
        sys.stderr.reconfigure(encoding='utf-8', line_buffering=True)
    mode = sys.argv.pop(1)
    if mode == 'fgm.py':
        from fgm import main
        main()
    elif mode == 'pdf_table.py':
        from pdf_table import main
        main()
    elif mode == 'studio':
        from studio_worker import main
        main()
    elif mode == 'generator-export':
        import json
        from pathlib import Path
        from openfoam_case import CaseOptions,export_case
        request=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
        result=export_case(request['source'],request['destination'],CaseOptions(**request['options']),
                           dry_run=request.get('dry_run',False),solids=request.get('solids',[]),write_case_files=request.get('write_case_files',False),boundary_setup=request.get('boundary_setup'))
        Path(request['report']).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(result,ensure_ascii=False,indent=2))
    elif mode == '--ui-test':
        from native_studio import main
        sys.argv.insert(1,'--ui-test')
        raise SystemExit(main())
    elif mode == '--native-test':
        from native_check import main
        main()
    elif mode == '--self-test':
        from packaging_check import main
        main()
    else:
        raise SystemExit(f'Unknown worker mode: {mode}')
