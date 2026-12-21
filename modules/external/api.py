from typing import Dict
import requests

DEFAULT_TIMEOUT = (5, 30)

def send_external_request(url, headers: Dict = None, data: Dict = None, type: int = 1, https: bool = False):
    headers = dict(headers) if headers else {}
    data = dict(data) if data else {}
    try:
        if type == 1:
            if not data:
                response = requests.get(url, headers=headers, verify=True, timeout=DEFAULT_TIMEOUT)
            else:
                response = requests.get(url, headers=headers, params=data, verify=True, timeout=DEFAULT_TIMEOUT)
        elif type == 2:
            response = requests.post(url, headers=headers, json=data, allow_redirects=True, verify=True, timeout=DEFAULT_TIMEOUT)
        elif type == 3:
            response = requests.get(url, headers=headers, verify=True, timeout=DEFAULT_TIMEOUT)
        elif type == 4:
            response = requests.put(url, headers=headers, json=data, allow_redirects=True, verify=True, timeout=DEFAULT_TIMEOUT)
        elif type == 5:
            response = requests.delete(url, headers=headers, json=data, allow_redirects=True, verify=True, timeout=DEFAULT_TIMEOUT)
        elif type == 6:
            response = requests.patch(url, headers=headers, json=data, allow_redirects=True, verify=True, timeout=DEFAULT_TIMEOUT)
        else:
            return {
                'status': False,
                'message': 'Invalid type',
                'data': None,
                'status_code': 0,
            }

        try:
            resp_data = response.json()
        except ValueError:
            resp_data = response.text

        return {
            'status': True,
            'message': 'Success',
            'data': resp_data,
            'status_code': response.status_code,
        }

    except requests.exceptions.RequestException as e:
        return {
            'status': False,
            'message': str(e),
            'data': None,
            'status_code': 0,
            'network_error': True,
        }
