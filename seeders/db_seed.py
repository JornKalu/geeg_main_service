from sqlalchemy.orm import Session
from seeders.location_seed import run_location_seeder
from seeders.user_seed import run_user_seeder
from seeders.settings_seed import run_settings_seeder
# from modules.utils.tools import truncate_all_tables
import traceback

def run_seed(db: Session):
    try:
        # tru = truncate_all_tables(db=db)
        # if tru['status'] == False:
        #     return tru
        # else:
        #     print(run_location_seeder(db=db))
        #     print(run_user_seeder(db=db))
        #     return {
        #         'status': True,
        #         'message': 'Seeders ran successfully!'
        #     }
        print(run_location_seeder(db=db))
        print(run_user_seeder(db=db))
        print(run_settings_seeder(db=db))
        return {
            'status': True,
            'message': 'Seeders ran successfully!'
        }
    except Exception as e:
        err = "Stack Trace - %s \n" % (traceback.format_exc())
        return {
            'status': False,
            'message': err
        }