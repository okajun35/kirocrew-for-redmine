#!/bin/sh
# 検証用 Redmine の初期化（既定データ投入・REST 有効化・管理者キー取得）
for n in rb-redmine51 rb-redmine6; do
  for i in $(seq 1 60); do docker logs $n 2>&1 | grep -q -E 'Listening on|WEBrick::HTTPServer#start|Puma starting' && break; sleep 5; done
  docker exec -e RAILS_ENV=production $n bundle exec rake redmine:load_default_data REDMINE_LANG=en
  docker exec -e RAILS_ENV=production $n bundle exec rails runner "Setting.rest_api_enabled='1'; u=User.find_by_login('admin'); u.must_change_passwd=false; u.save!; puts 'KEY='+u.api_key" > key-$n.txt 2>&1
done
echo done
