"""BAT entry point for the standalone table generator."""
import multiprocessing
if __name__=='__main__':
    multiprocessing.freeze_support()
    from generator_gui import main
    raise SystemExit(main())
